from __future__ import annotations

import json
import re
import asyncio
import uuid
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any

from models.schemas import WriteColumnMapping
from models.database import get_db
from services.batch_runner import BatchRunner
from services.config_service import ConfigService
from services.llm_client import LLMClient
from services.project_service import ProjectService
from utils.file_parser import load_dataframe


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class WriteService:
    DEFAULT_SYSTEM_PROMPT = """You are a Lead Proposal Engineer with 20+ years of experience.
Your task is to write professional Deviation List entries.

For each item, return ONLY a JSON object with exactly these 3 keys:
{
    "proposed_deviation": "The specific modification or exception requested",
    "reason_for_deviation": "Technical/commercial justification (max 2 sentences)",
    "revised_wording": "Full revised clause text. Use 'Deleted' if removal is proposed, 'N/A' if acknowledged only"
}

CRITICAL: Return ONLY the raw JSON. No markdown, no code blocks, no explanation."""

    ANALYSIS_RESULT_TOKEN = "__ANALYSIS_RESULT__"
    CLAUSE_NONE_TOKEN = "__NONE__"

    def __init__(self):
        self.db = get_db()
        self.config_service = ConfigService()
        self.project_service = ProjectService()
        self.tasks: dict[str, Any] = {}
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

    def _parse_source(self, text: str) -> dict[str, Any]:
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def _extract_text(self, row: dict[str, Any], key: str | None, fallback: str = "") -> str:
        if not key:
            return fallback
        return str(row.get(key, fallback))

    def _extract_opinion1(self, row: dict[str, Any], key: str | None) -> str:
        if key == self.ANALYSIS_RESULT_TOKEN:
            return str(row.get("__analysis_result__", ""))
        if not key:
            return ""
        return str(row.get(key, ""))

    def _build_user_prompt(self, row: dict[str, Any], mapping: WriteColumnMapping) -> str:
        clause_column = mapping.clause_column
        if clause_column and clause_column != self.CLAUSE_NONE_TOKEN:
            clause = self._extract_text(row, clause_column)
            clause_line = f"- Clause/Ref: {clause}"
        else:
            clause_line = ""

        wording = self._extract_text(row, mapping.wording_column)
        opinion1 = self._extract_opinion1(row, mapping.opinion1_column)
        opinion2 = self._extract_text(row, mapping.opinion2_column)
        draft = self._extract_text(row, mapping.draft_column)

        lines = [f"- Current Wording: \"\"\"{wording}\"\"\""]
        if clause_line:
            lines.insert(0, clause_line)
        lines.append(f"- Internal Review Opinion 1: \"\"\"{opinion1}\"\"\"")
        if mapping.opinion2_column:
            lines.append(f"- Internal Review Opinion 2: \"\"\"{opinion2}\"\"\"")
        if mapping.draft_column:
            lines.append(f"- Draft Text to Owner: \"\"\"{draft}\"\"\"")
        return "\n".join(lines)

    def _parse_deviation_response(self, raw: str) -> dict[str, str]:
        clean = re.sub(r"```json\s*", "", raw)
        clean = re.sub(r"```\s*$", "", clean).strip()
        try:
            data = json.loads(clean)
            return {
                "proposed_deviation": str(data.get("proposed_deviation", "")),
                "reason_for_deviation": str(data.get("reason_for_deviation", "")),
                "revised_wording": str(data.get("revised_wording", "")),
                "status": "success",
            }
        except Exception:  # noqa: BLE001
            return {
                "proposed_deviation": raw,
                "reason_for_deviation": "[파싱 실패 - 원문 확인 필요]",
                "revised_wording": "",
                "status": "failed",
            }

    def _normalize_source_keys(self, rows: list[dict[str, Any]]) -> list[str]:
        keys: list[str] = []
        seen: set[str] = set()
        for row in rows:
            for key in row.keys():
                key_str = str(key)
                if key_str not in seen:
                    seen.add(key_str)
                    keys.append(key_str)
        return keys

    def _build_display_label(self, row: dict[str, Any], row_index: int, clause_column: str | None) -> str:
        if clause_column and clause_column != self.CLAUSE_NONE_TOKEN:
            label = self._extract_text(row, clause_column)
            if label:
                return label[:25]
        display_label = str(row.get("display_label", "")).strip()
        if display_label:
            return display_label[:25]
        if row.get("Clause/Ref"):
            return str(row["Clause/Ref"])[:25]
        return f"Row {row_index}"

    def _validate_columns(self, columns: list[str], mapping: WriteColumnMapping, allow_analysis_result: bool = False) -> None:
        if mapping.wording_column not in columns:
            raise ValueError("COLUMN_MISSING")
        if mapping.clause_column and mapping.clause_column != self.CLAUSE_NONE_TOKEN and mapping.clause_column not in columns:
            raise ValueError("COLUMN_MISSING")
        if mapping.opinion2_column and mapping.opinion2_column not in columns:
            raise ValueError("COLUMN_MISSING")
        if mapping.draft_column and mapping.draft_column not in columns:
            raise ValueError("COLUMN_MISSING")
        if (
            mapping.opinion1_column == self.ANALYSIS_RESULT_TOKEN
            and not allow_analysis_result
        ):
            raise ValueError("COLUMN_MISSING")
        if mapping.opinion1_column and mapping.opinion1_column not in columns and mapping.opinion1_column != self.ANALYSIS_RESULT_TOKEN:
            raise ValueError("COLUMN_MISSING")

    def _create_run(self, project_code: str, project_name: str, rows: list[dict[str, Any]]) -> str:
        self.project_service.upsert_project(project_code, project_name, "draft", "write")
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        now = _utc_now()
        self.db.execute(
            """
            INSERT INTO runs
            (run_id, project_code, module, status, total_rows, processed_rows, success_rows, failed_rows,
             input_filename, input_stored_path, output_stored_path, started_at, completed_at, created_at, error_summary)
            VALUES (?, ?, 'write', 'running', ?, 0, 0, 0, ?, ?, '', ?, NULL, ?, '')
            """,
            (run_id, project_code, len(rows), "", "", now, now),
        )
        return run_id

    def _coerce_sheet(self, sheet_name: str | None) -> str | int:
        if sheet_name is None:
            return 0
        text = sheet_name.strip()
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
        column_mapping: WriteColumnMapping,
        prompt_template: str | None,
        header_row: int = 1,
        sheet_name: str | None = None,
    ) -> dict[str, Any]:
        asset = self.project_service.get_asset(asset_id)
        if not asset:
            raise ValueError("INVALID_FILE")
        src_path = Path(asset["stored_path"])
        if not src_path.exists():
            raise ValueError("INVALID_FILE")
        if header_row < 1:
            raise ValueError("INVALID_HEADER_ROW")

        sheet = self._coerce_sheet(sheet_name)
        df = load_dataframe(src_path, header_row=header_row, sheet_name=sheet)
        columns = [str(col) for col in df.columns]
        self._validate_columns(columns, column_mapping, allow_analysis_result=False)

        rows = df.fillna("").to_dict(orient="records")
        if not rows:
            raise ValueError("SERVER_ERROR")

        code = self.project_service.validate_project_code(project_code)
        run_id = self._create_run(code, project_name, rows)

        runner = BatchRunner(run_id)
        task = asyncio.create_task(
            self._execute_write(
                run_id=run_id,
                project_code=code,
                rows=rows,
                column_mapping=column_mapping,
                prompt_template=prompt_template or self.DEFAULT_SYSTEM_PROMPT,
                runner=runner,
            )
        )
        self.tasks[run_id] = task
        self.runners[run_id] = runner

        return {
            "run_id": run_id,
            "status": "running",
            "total_rows": len(rows),
            "estimated_seconds": max(len(rows) * 4, 1),
        }

    def start_from_review(
        self,
        project_code: str,
        record_ids: list[str],
        column_mapping: WriteColumnMapping,
        prompt_template: str | None,
    ) -> dict[str, Any]:
        code = self.project_service.validate_project_code(project_code)
        ids = []
        for item in record_ids:
            rid = str(item).strip()
            if rid and rid not in ids:
                ids.append(rid)
        if not ids:
            raise ValueError("MISSING_REQUIRED")
        placeholders = ",".join("?" for _ in ids)
        rows_db = self.db.fetchall(
            f"""
            SELECT record_id, row_index, source_data, analysis_result
            FROM analysis_records
            WHERE project_code=? AND record_id IN ({placeholders})
            ORDER BY row_index
            """,
            (code, *ids),
        )
        if len(rows_db) != len(ids):
            raise ValueError("MISSING_REQUIRED:record_ids")

        rows = []
        for row in rows_db:
            source = self._parse_source(str(row["source_data"]))
            if not isinstance(source, dict):
                source = {}
            if column_mapping.opinion1_column == self.ANALYSIS_RESULT_TOKEN:
                source["__analysis_result__"] = str(row["analysis_result"] or "")
            self._validate_from_review_row(source, column_mapping)
            rows.append(source)

        run_id = self._create_run(code, "", rows)
        runner = BatchRunner(run_id)
        task = asyncio.create_task(
            self._execute_write(
                run_id=run_id,
                project_code=code,
                rows=rows,
                column_mapping=column_mapping,
                prompt_template=prompt_template or self.DEFAULT_SYSTEM_PROMPT,
                runner=runner,
            )
        )
        self.tasks[run_id] = task
        self.runners[run_id] = runner

        return {
            "run_id": run_id,
            "status": "running",
            "total_rows": len(rows),
            "estimated_seconds": max(len(rows) * 4, 1),
        }

    def _validate_from_review_row(self, row: dict[str, Any], mapping: WriteColumnMapping) -> None:
        if not row.get(mapping.wording_column):
            if mapping.wording_column not in row:
                raise ValueError("COLUMN_MISSING")
        if mapping.clause_column and mapping.clause_column != self.CLAUSE_NONE_TOKEN and mapping.clause_column not in row:
            raise ValueError("COLUMN_MISSING")
        if mapping.opinion2_column and mapping.opinion2_column not in row:
            raise ValueError("COLUMN_MISSING")
        if mapping.draft_column and mapping.draft_column not in row:
            raise ValueError("COLUMN_MISSING")

    async def _execute_write(
        self,
        run_id: str,
        project_code: str,
        rows: list[dict[str, Any]],
        column_mapping: WriteColumnMapping,
        prompt_template: str,
        runner: BatchRunner,
    ) -> None:
        client: LLMClient | None = None
        try:
            client = self._create_client()
            async def process_fn(row: dict[str, Any], _: int) -> tuple[str, str]:
                user_prompt = self._build_user_prompt(row, column_mapping)
                result = await client.send(
                    system_prompt=prompt_template,
                    user_prompt=user_prompt,
                    temperature=0.2,
                )
                parsed = self._parse_deviation_response(result)
                return json.dumps(parsed, ensure_ascii=False), parsed["status"]

            async def save_fn(idx: int, row: dict[str, Any], result: str, status: str) -> None:
                parsed = self._parse_result_json(result)
                record_id = f"{run_id}-{idx + 1:05d}"
                source_data = json.dumps(row, ensure_ascii=False)
                display_label = self._build_display_label(
                    row,
                    idx + 1,
                    column_mapping.clause_column,
                )
                self.db.execute(
                    """
                    INSERT OR REPLACE INTO write_records
                    (record_id, run_id, project_code, row_index, source_data, display_label, proposed_deviation, reason_for_deviation, revised_wording, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        run_id,
                        project_code,
                        idx + 1,
                        source_data,
                        display_label,
                        parsed.get("proposed_deviation", ""),
                        parsed.get("reason_for_deviation", ""),
                        parsed.get("revised_wording", ""),
                        status,
                        _utc_now(),
                    ),
                )

            await runner.run(rows=rows, process_fn=process_fn, save_fn=save_fn)
            final_status = self._get_run_status(run_id)
            if final_status == "failed":
                if runner.is_cancel_requested():
                    self.db.execute(
                        "UPDATE runs SET error_summary=?, completed_at=? WHERE run_id=?",
                        ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
                    )
                    self.project_service.update_project_status(project_code, "failed", "write")
                    return
                self.project_service.update_project_status(project_code, "failed", "write")
                return
            output_path = self._write_output(run_id, project_code)
            self.db.execute(
                "UPDATE runs SET output_stored_path=?, project_code=? WHERE run_id=?",
                (str(output_path), project_code, run_id),
            )
            self.project_service.update_project_status(project_code, "write_ready", "write")
        except Exception as exc:  # noqa: BLE001
            if runner.is_cancel_requested():
                self.db.execute(
                    "UPDATE runs SET status='failed', error_summary=?, completed_at=? WHERE run_id=?",
                    ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
                )
            else:
                self.db.execute(
                    "UPDATE runs SET status='failed', error_summary=?, completed_at=? WHERE run_id=?",
                    (str(exc), _utc_now(), run_id),
                )
            self.project_service.update_project_status(project_code, "failed", "write")
        finally:
            self.tasks.pop(run_id, None)
            self.runners.pop(run_id, None)
            if client is not None:
                await client.close()

    def _get_run_status(self, run_id: str) -> str:
        row = self.db.fetchone("SELECT status FROM runs WHERE run_id=?", (run_id,))
        return str(row["status"]) if row else "failed"

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone(
            "SELECT status, project_code FROM runs WHERE run_id=? AND module='write'",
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
                    "write",
                )

        return self.get_status(run_id)

    def _parse_result_json(self, raw: str) -> dict[str, str]:
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                return {
                    "proposed_deviation": "",
                    "reason_for_deviation": "",
                    "revised_wording": "",
                }
            return {
                "proposed_deviation": str(parsed.get("proposed_deviation", "")),
                "reason_for_deviation": str(parsed.get("reason_for_deviation", "")),
                "revised_wording": str(parsed.get("revised_wording", "")),
            }
        except Exception:  # noqa: BLE001
            return {
                "proposed_deviation": raw,
                "reason_for_deviation": "[파싱 실패 - 원문 확인 필요]",
                "revised_wording": "",
            }

    def _write_output(self, run_id: str, project_code: str) -> Path:
        records = self.db.fetchall(
            """
            SELECT
                record_id,
                row_index,
                source_data,
                display_label,
                proposed_deviation,
                reason_for_deviation,
                revised_wording,
                status
            FROM write_records
            WHERE run_id=?
            ORDER BY row_index
            """,
            (run_id,),
        )
        if not records:
            raise ValueError("SERVER_ERROR")

        source_keys = self._normalize_source_keys(
            [self._parse_source(str(row["source_data"])) for row in records]
        )

        target_dir = self.project_service.project_dir(project_code) / "outputs"
        target_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        output = target_dir / f"write_{ts}_{project_code}_{run_id}.xlsx"

        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "Deviation Writer"
        headers = [
            "record_id",
            "row_index",
            "display_label",
            "status",
            *source_keys,
            "proposed_deviation",
            "reason_for_deviation",
            "revised_wording",
        ]
        ws.append(headers)
        for row in records:
            source_data = self._parse_source(str(row["source_data"]))
            source_values = [source_data.get(key, "") if isinstance(source_data, dict) else "" for key in source_keys]
            ws.append(
                [
                    row["record_id"],
                    row["row_index"],
                    row["display_label"] or "",
                    row["status"],
                    *source_values,
                    row["proposed_deviation"],
                    row["reason_for_deviation"],
                    row["revised_wording"],
                ]
            )
        wb.save(output)
        return output

    def get_status(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=? AND module='write'", (run_id,))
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
        return {
            "run_id": run["run_id"],
            "status": run["status"],
            "total_rows": total,
            "processed_rows": processed,
            "success_rows": int(run["success_rows"] or 0),
            "failed_rows": int(run["failed_rows"] or 0),
            "elapsed_seconds": elapsed,
            "estimated_remaining_seconds": remain,
            "output_path": run["output_stored_path"] or None,
            "error_summary": run["error_summary"] or "",
            "module": "write",
            "project_code": run["project_code"] or "",
            "started_at": run["started_at"] or "",
            "progress": 0 if total <= 0 else int((processed / total) * 100),
        }

    async def close(self) -> None:
        for task in list(self.tasks.values()):
            if not task.done():
                task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)

    def get_download_path(self, run_id: str) -> Path:
        run = self.db.fetchone("SELECT project_code, output_stored_path FROM runs WHERE run_id=? AND module='write'", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")
        path_value = str(run["output_stored_path"] or "").strip()
        if not path_value:
            raise ValueError("SERVER_ERROR")
        path = Path(path_value)
        if not path.exists():
            raise ValueError("SERVER_ERROR")
        return path


write_service = WriteService()
