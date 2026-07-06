from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import math

from config import DEFAULT_ANALYZE_SYSTEM_PROMPT
from models.database import get_db
from models.schemas import AnalyzeContextFields
from services.batch_runner import BatchRunner
from services.config_service import ConfigService
from services.llm_client import LLMClient
from services.project_service import ProjectService
from utils.file_parser import FileParserError, load_dataframe


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class _SafePromptFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class AnalyzeService:
    def __init__(self):
        self.db = get_db()
        self.config_service = ConfigService()
        self.project_service = ProjectService()
        self.tasks: dict[str, asyncio.Task] = {}
        self.runners: dict[str, BatchRunner] = {}

    def _create_client(self) -> LLMClient:
        creds = self.config_service.get_runtime_credentials()
        required = ["base_url", "model_id", "api_key"]
        for key in required:
            if not creds.get(key):
                raise ValueError(f"MISSING_REQUIRED:{key}")
        return LLMClient(
            base_url=creds["base_url"],
            model_id=creds["model_id"],
            api_key=creds["api_key"],
            user_email=creds.get("user_email", ""),
        )

    def _build_context(self, context_fields: AnalyzeContextFields | None, legacy_analysis_context: str) -> dict[str, str]:
        fields = context_fields or AnalyzeContextFields()
        other_context = (fields.other_context or "").strip()
        if not other_context and legacy_analysis_context:
            other_context = legacy_analysis_context.strip()
        return {
            "doc_type": fields.doc_type or "",
            "epc_contractor": fields.epc_contractor or "",
            "owner": fields.owner or "",
            "other_context": other_context,
            "analysis_context": legacy_analysis_context or "",
        }

    def _format_prompt(self, template: str, context: dict[str, Any]) -> str:
        return template.format_map(_SafePromptFormatDict(context))

    def _normalize_label(self, value: Any) -> str | None:
        text = str(value).strip() if value is not None else ""
        if not text or text.lower() == "nan":
            return None
        return text[:25]

    def _build_display_label(self, row: dict[str, Any], row_index: int, id_column: str | None) -> str:
        if id_column and id_column in row:
            label = self._normalize_label(row.get(id_column))
            if label:
                return label
        return f"Row {row_index}"

    def _get_run_status(self, run_id: str) -> str:
        row = self.db.fetchone("SELECT status FROM runs WHERE run_id=?", (run_id,))
        return str(row["status"]) if row else "failed"

    def _coerce_sheet(self, sheet_name: str | int | None) -> str | int:
        if sheet_name is None:
            return 0
        text = str(sheet_name).strip()
        if not text:
            return 0
        if text.isdigit():
            return int(text)
        return text

    def start_run(
        self,
        project_code: str,
        project_name: str,
        asset_id: str,
        primary_column: str | None = None,
        context_columns: list[str] | None = None,
        analysis_context: str = "",
        prompt_template: str | None = None,
        *,
        header_row: int = 1,
        sheet_name: str | None = None,
        id_column: str | None = None,
        context_fields: AnalyzeContextFields | None = None,
    ) -> dict[str, Any]:
        code = self.project_service.validate_project_code(project_code)
        asset = self.project_service.get_asset(asset_id)
        if not asset:
            raise ValueError("INVALID_FILE")
        path = Path(asset["stored_path"])
        if not path.exists():
            raise ValueError("INVALID_FILE")
        if header_row < 1:
            raise ValueError("INVALID_HEADER_ROW")
        sheet = self._coerce_sheet(sheet_name)

        try:
            df = load_dataframe(path, header_row=header_row, sheet_name=sheet)
        except FileParserError as exc:
            raise ValueError(exc.error_code) from exc
        except ValueError as exc:
            # csv/xlsx parsing failure fallback
            raise ValueError("INVALID_FILE") from exc

        if id_column:
            if id_column not in df.columns:
                raise ValueError("COLUMN_MISSING")
        elif primary_column and primary_column not in df.columns:
            raise ValueError("COLUMN_MISSING")
        if context_columns:
            # 구 포맷 호환성. 기존 호출에서 유효성 검사만 목적.
            missing = [name for name in context_columns if name not in df.columns]
            if missing:
                raise ValueError("COLUMN_MISSING")

        if context_columns is not None:
            # 실제 분석 입력은 행 전체 JSON로 고정하므로 context_columns 사용 안함
            pass

        prompt_context = self._build_context(context_fields, analysis_context)
        prompt_template = (prompt_template or DEFAULT_ANALYZE_SYSTEM_PROMPT).strip()
        if not prompt_template:
            prompt_template = DEFAULT_ANALYZE_SYSTEM_PROMPT

        self.project_service.upsert_project(code, project_name, "draft", "analyze")
        self.config_service.set_last_context("analyze", code)

        run_id = f"run_{uuid.uuid4().hex[:8]}"
        now = _utc_now()
        total_rows = int(len(df))
        self.db.execute(
            """
            INSERT INTO runs
            (run_id, project_code, module, status, total_rows, processed_rows, success_rows, failed_rows,
             input_filename, input_stored_path, output_stored_path, started_at, completed_at, created_at, error_summary)
            VALUES (?, ?, 'analyze', 'running', ?, 0, 0, 0, ?, ?, '', ?, NULL, ?, '')
            """,
            (run_id, code, total_rows, asset["filename"], str(path), now, now),
        )

        runner = BatchRunner(run_id)
        task = asyncio.create_task(
            self._execute(
                run_id=run_id,
                project_code=code,
                rows=df.fillna("").to_dict(orient="records"),
                prompt_template=prompt_template,
                context=prompt_context,
                id_column=id_column,
                runner=runner,
            )
        )
        self.tasks[run_id] = task
        self.runners[run_id] = runner

        return {
            "run_id": run_id,
            "status": "running",
            "total_rows": total_rows,
            "estimated_seconds": max(total_rows * 5, 1),
        }

    async def _execute(
        self,
        run_id: str,
        project_code: str,
        rows: list[dict[str, Any]],
        prompt_template: str,
        context: dict[str, str],
        id_column: str | None = None,
        runner: BatchRunner | None = None,
    ) -> None:
        client: LLMClient | None = None
        runner = runner or BatchRunner(run_id)
        if runner.run_id != run_id:
            raise ValueError("SERVER_ERROR")
        has_row_placeholder = "{context_placeholder}" in prompt_template
        analysis_context = (context.get("other_context") or context.get("analysis_context") or "").strip()
        base_context = dict(context)

        async def process_fn(row: dict[str, Any], _: int) -> tuple[str, str]:
            row_context = json.dumps(row, ensure_ascii=False, indent=2)
            if has_row_placeholder:
                row_prompt_context = dict(base_context)
                row_prompt_context["context_placeholder"] = row_context
                row_prompt_context["item_data"] = row_context
                resolved_prompt = self._format_prompt(prompt_template, row_prompt_context)
                user_prompt = "위 항목을 분석해주세요."
                system_prompt = resolved_prompt
            else:
                resolved_prompt = self._format_prompt(prompt_template, base_context)
                user_prompt = (
                    f"{resolved_prompt}\n\n"
                    f"[Analysis Context]\n{analysis_context}\n\n"
                    f"[Item Data]\n```json\n{row_context}\n```\n\n"
                    "위 항목을 분석해주세요."
                )
                system_prompt = DEFAULT_ANALYZE_SYSTEM_PROMPT

            result = await client.send(system_prompt=system_prompt, user_prompt=user_prompt)
            return result, "success"

        async def save_fn(idx: int, row: dict[str, Any], result: str, status: str) -> None:
            display_label = self._build_display_label(row, idx + 1, id_column)
            record_id = f"{project_code}-{run_id[:8]}-{idx + 1:05d}"
            self.db.execute(
                """
                INSERT OR REPLACE INTO analysis_records
                (record_id, run_id, project_code, row_index, display_label, source_data, analysis_result, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    run_id,
                    project_code,
                    idx + 1,
                    display_label,
                    json.dumps(row, ensure_ascii=False),
                    result,
                    status,
                    _utc_now(),
                ),
            )

        try:
            client = self._create_client()
            await runner.run(rows=rows, process_fn=process_fn, save_fn=save_fn)
            final_status = self._get_run_status(run_id)
            if final_status == "failed":
                if runner.is_cancel_requested():
                    self.db.execute(
                        "UPDATE runs SET error_summary=?, completed_at=? WHERE run_id=?",
                        ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
                    )
                self.project_service.update_project_status(project_code, "failed", "analyze")
                return
            output_path = self._write_output(run_id, project_code)
            self.db.execute(
                "UPDATE runs SET output_stored_path=?, error_summary='' WHERE run_id=?",
                (str(output_path), run_id),
            )
            self.project_service.update_project_status(project_code, "review_ready", "analyze")
        except Exception as exc:  # noqa: BLE001
            if runner.is_cancel_requested():
                self.db.execute(
                    "UPDATE runs SET status='failed', error_summary=?, completed_at=? WHERE run_id=?",
                    ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
                )
                self.project_service.update_project_status(project_code, "failed", "analyze")
                return
            self.db.execute(
                "UPDATE runs SET status='failed', error_summary=?, completed_at=? WHERE run_id=?",
                (str(exc), _utc_now(), run_id),
            )
            self.project_service.update_project_status(project_code, "failed", "analyze")
        finally:
            self.tasks.pop(run_id, None)
            self.runners.pop(run_id, None)
            if client is not None:
                await client.close()

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone(
            "SELECT status, project_code FROM runs WHERE run_id=? AND module='analyze'",
            (run_id,),
        )
        if not run:
            raise ValueError("MISSING_REQUIRED:run_id")

        runner = self.runners.get(run_id)
        task = self.tasks.get(run_id)
        if run["status"] == "running" and (runner or task):
            if runner is not None:
                runner.request_cancel()
            elif task is not None and not task.done():
                task.cancel()
            self.db.execute(
                "UPDATE runs SET status='failed', error_summary=?, completed_at=? WHERE run_id=?",
                ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
            )
            if run["project_code"]:
                self.project_service.update_project_status(
                    str(run["project_code"]),
                    "failed",
                    "analyze",
                )

        return self.get_status(run_id)

    def _write_output(self, run_id: str, project_code: str) -> Path:
        rows = self.db.fetchall(
            """
            SELECT record_id, row_index, source_data, analysis_result, status, COALESCE(display_label, '') AS display_label
            FROM analysis_records
            WHERE run_id=?
            ORDER BY row_index
            """,
            (run_id,),
        )
        target_dir = self.project_service.project_dir(project_code) / "outputs"
        target_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        output = target_dir / f"analyze_{ts}_{project_code}_{run_id}.json"
        payload = []
        for row in rows:
            payload.append(
                {
                    "record_id": row["record_id"],
                    "row_index": row["row_index"],
                    "display_label": row["display_label"],
                    "source_data": json.loads(row["source_data"]),
                    "analysis_result": row["analysis_result"],
                    "status": row["status"],
                }
            )
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return output

    def get_status(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=? AND module='analyze'", (run_id,))
        if not run:
            raise ValueError("MISSING_REQUIRED:run_id")

        started = run["started_at"]
        completed = run["completed_at"]
        elapsed = 0
        if started:
            start = _parse_utc(started)
            end = _parse_utc(completed) if completed else datetime.now(timezone.utc)
            elapsed = max(int((end - start).total_seconds()), 0)
        processed = int(run["processed_rows"] or 0)
        total = int(run["total_rows"] or 0)
        remain = 0
        if run["status"] == "running" and processed > 0 and elapsed > 0 and total > processed:
            remain = int((elapsed / processed) * (total - processed))
        progress = 0 if total <= 0 else math.floor((processed / total) * 100)

        return {
            "run_id": run_id,
            "status": run["status"],
            "total_rows": total,
            "processed_rows": processed,
            "success_rows": int(run["success_rows"] or 0),
            "failed_rows": int(run["failed_rows"] or 0),
            "elapsed_seconds": elapsed,
            "estimated_remaining_seconds": remain,
            "output_path": run["output_stored_path"] or None,
            "error_summary": run["error_summary"] or "",
            "project_code": run["project_code"] or None,
            "started_at": run["started_at"] or None,
            "progress": progress,
            "module": "analyze",
        }

    async def close(self) -> None:
        for task in list(self.tasks.values()):
            if not task.done():
                task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)


analyze_service = AnalyzeService()
