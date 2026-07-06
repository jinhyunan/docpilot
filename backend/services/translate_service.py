import asyncio
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from config import DEFAULT_TRANSLATE_SYSTEM_PROMPT, PATHS
from models.database import get_db
from services.batch_runner import BatchRunner
from services.config_service import ConfigService
from services.llm_client import LLMClient
from services.project_service import ProjectService
from utils.file_parser import get_sheet_names, load_dataframe, validate_header_row


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_translation_response(raw: str) -> str:
    try:
        clean = re.sub(r"```json\s*", "", raw)
        clean = re.sub(r"```\s*$", "", clean).strip()
        data = json.loads(clean)
        return data.get("translated_text", raw)
    except Exception:  # noqa: BLE001
        return raw


class TranslateService:
    RUN_OPTIONS_COLUMN = "translate_run_options"

    def __init__(self):
        self.db = get_db()
        self.config_service = ConfigService()
        self.project_service = ProjectService()
        self.tasks: dict[str, asyncio.Task] = {}
        self.runners: dict[str, BatchRunner] = {}
        self._run_options_cache: dict[str, dict[str, Any]] = {}
        self._active_clients: set[LLMClient] = set()
        self._run_options_ready = False

    def _create_client(self) -> LLMClient:
        creds = self.config_service.get_runtime_credentials()
        required = ["base_url", "model_id", "api_key"]
        for key in required:
            if not creds.get(key):
                raise ValueError(f"MISSING_REQUIRED:{key}")
        client = LLMClient(
            base_url=creds["base_url"],
            model_id=creds["model_id"],
            api_key=creds["api_key"],
            user_email=creds.get("user_email", ""),
        )
        self._active_clients.add(client)
        return client

    def _close_client(self, client: LLMClient | None) -> None:
        if client is None:
            return
        self._active_clients.discard(client)

    async def _release_client(self, client: LLMClient | None) -> None:
        if client is None:
            return
        self._active_clients.discard(client)
        try:
            await client.close()
        except Exception:
            pass

    async def close(self) -> None:
        clients = list(self._active_clients)
        self._active_clients.clear()
        for client in clients:
            try:
                await client.close()
            except Exception:
                pass

    async def translate_text_once(
        self,
        text: str,
        system_prompt: str | None = None,
        context: str | None = None,
    ) -> dict[str, Any]:
        """Translate a single free-form string.

        Simpler than the run pipeline — no DB rows, no BatchRunner, no run_id.
        Uses the same LLMClient send/parse path as the column/fullfile
        modes so the user gets a consistent result shape (JSON with
        translated_text), and surfaces the same error-code taxonomy.
        """
        source = (text or "").strip()
        if not source:
            raise ValueError("INVALID_REQUIRED:text")

        effective_prompt = (system_prompt or "").strip() or DEFAULT_TRANSLATE_SYSTEM_PROMPT
        user_prompt = source
        if context:
            user_prompt = f"[Context]\n{context.strip()}\n\n[Source]\n{source}"

        client: LLMClient | None = None
        try:
            client = self._create_client()
            raw, elapsed_ms = await client.timed_send(
                system_prompt=effective_prompt, user_prompt=user_prompt
            )
            translated = parse_translation_response(raw)
            return {
                "success": True,
                "translated_text": translated,
                "elapsed_ms": elapsed_ms,
            }
        finally:
            await self._release_client(client)

    def _ensure_run_options_column(self) -> None:
        if self._run_options_ready:
            return
        cols = self.db.fetchall("PRAGMA table_info(runs)")
        col_names = {row[1] for row in cols}
        if self.RUN_OPTIONS_COLUMN not in col_names:
            self.db.execute(
                f"ALTER TABLE runs ADD COLUMN {self.RUN_OPTIONS_COLUMN} TEXT DEFAULT ''"
            )
        self._run_options_ready = True

    def _save_run_options(self, run_id: str, options: dict[str, Any]) -> None:
        self._run_options_cache[run_id] = options
        self._ensure_run_options_column()
        self.db.execute(
            f"UPDATE runs SET {self.RUN_OPTIONS_COLUMN}=? WHERE run_id=?",
            (json.dumps(options, ensure_ascii=False), run_id),
        )

    def _load_run_options(self, run_id: str) -> dict[str, Any]:
        if run_id in self._run_options_cache:
            return self._run_options_cache[run_id]

        self._ensure_run_options_column()
        row = self.db.fetchone(f"SELECT {self.RUN_OPTIONS_COLUMN} FROM runs WHERE run_id=?", (run_id,))
        if not row:
            return {}
        raw = row[self.RUN_OPTIONS_COLUMN]
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
            return {}
        except json.JSONDecodeError:
            return {}

    def _resolve_sheets(self, path: Path, sheets: list[str] | None) -> list[str]:
        available = get_sheet_names(path)
        if not available:
            return ["0"]

        if not sheets:
            return [str(available[0])]

        requested = [str(s).strip() for s in sheets if str(s).strip()]
        if not requested:
            return [str(available[0])]

        missing = [name for name in requested if name not in available]
        if missing:
            raise ValueError(f"INVALID_REQUIRED:{','.join(missing)}")

        return list(dict.fromkeys(requested))

    @staticmethod
    def _resolve_sheet_param(sheet_name: str, has_sheets: bool) -> str | int:
        return 0 if (not has_sheets and sheet_name == "0") else sheet_name

    @staticmethod
    def _find_column(df_columns: list[Any], target: str) -> Any | None:
        for col in df_columns:
            if str(col) == target:
                return col
        return None

    def _create_run_record(
        self,
        project_code: str,
        asset: dict[str, Any],
        total_rows: int,
        *,
        status: str = "running",
        run_options: dict[str, Any] | None = None,
    ) -> str:
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        now = _utc_now()
        self.db.execute(
            """
            INSERT INTO runs
            (run_id, project_code, module, status, total_rows, processed_rows, success_rows, failed_rows,
             input_filename, input_stored_path, output_stored_path, started_at, completed_at, created_at, error_summary)
            VALUES (?, ?, 'translate', ?, ?, 0, 0, 0, ?, ?, '', ?, NULL, ?, '')
            """,
            (
                run_id,
                project_code,
                status,
                total_rows,
                asset["filename"],
                str(asset["stored_path"]),
                now,
                now,
            ),
        )
        if run_options is not None:
            self._save_run_options(run_id, run_options)
        return run_id

    @staticmethod
    def _build_context_key(sheet_name: str, row_id: int | str, col_key: str) -> str:
        return f"{sheet_name}:{col_key}:{row_id}"

    def _start_background(self, run_id: str, task: asyncio.Task, runner: BatchRunner | None = None) -> None:
        self.tasks[run_id] = task
        if runner is not None:
            self.runners[run_id] = runner

    def _start_run_context(
        self,
        asset_id: str,
        project_code: str,
        header_row: int,
        sheets: list[str] | None,
    ) -> tuple[str, dict[str, Any], Path, list[str], int]:
        asset = self.project_service.get_asset(asset_id)
        if not asset:
            raise ValueError("INVALID_FILE")

        src_path = Path(asset["stored_path"])
        if not src_path.exists():
            raise ValueError("INVALID_FILE")

        resolved_sheets = self._resolve_sheets(src_path, sheets)
        sheet_count = len(get_sheet_names(src_path))
        has_sheets = sheet_count > 0
        for sheet_name in resolved_sheets:
            validate_header_row(
                src_path,
                header_row=header_row,
                sheet_name=self._resolve_sheet_param(sheet_name, has_sheets),
            )

        code = ""
        if project_code:
            code = self.project_service.validate_project_code(project_code)
            self.project_service.upsert_project(code, "", "draft", "translate")
            self.config_service.set_last_context("translate", code)
        else:
            self.config_service.set_last_context("translate", "")

        return code, asset, src_path, resolved_sheets, sheet_count

    def start_run(
        self,
        asset_id: str,
        text_column: str,
        context_column: str | None,
        system_prompt: str | None,
        project_code: str | None,
    ) -> dict[str, Any]:
        return self.start_column_run(
            asset_id=asset_id,
            text_column=text_column,
            context_column=context_column,
            system_prompt=system_prompt,
            project_code=project_code,
            header_row=1,
            sheets=None,
        )

    def start_column_run(
        self,
        asset_id: str,
        text_column: str,
        context_column: str | None,
        system_prompt: str | None,
        project_code: str | None,
        header_row: int,
        sheets: list[str] | None,
    ) -> dict[str, Any]:
        code, asset, src_path, resolved_sheets, sheet_count = self._start_run_context(
            asset_id=asset_id,
            project_code=project_code,
            header_row=header_row,
            sheets=sheets,
        )
        text_column = text_column.strip()

        rows: list[dict[str, Any]] = []
        has_sheets = sheet_count > 0
        resolved_system_prompt = system_prompt or DEFAULT_TRANSLATE_SYSTEM_PROMPT

        for sheet_name in resolved_sheets:
            df = load_dataframe(src_path, header_row=header_row, sheet_name=self._resolve_sheet_param(sheet_name, has_sheets)).fillna("")
            columns = list(df.columns)
            text_key = self._find_column(columns, text_column)
            if text_key is None:
                raise ValueError("COLUMN_MISSING")

            context_key = None
            if context_column:
                context_key = self._find_column(columns, context_column)
                if context_key is None:
                    raise ValueError("COLUMN_MISSING")

            for row_idx, row in df.iterrows():
                rows.append(
                    {
                        "sheet": sheet_name,
                        "row_id": row_idx,
                        "context_key": self._build_context_key(sheet_name, row_idx, str(text_key)),
                        "text": str(row[text_key]),
                        "context": str(row[context_key]) if context_key is not None else "",
                    }
                )

        if not rows:
            raise ValueError("INVALID_FILE")

        run_options = {
            "mode": "column",
            "text_column": text_column,
            "context_column": context_column,
            "system_prompt": resolved_system_prompt,
            "header_row": header_row,
            "sheets": resolved_sheets,
            "translate_header": False,
            "src_path": str(src_path),
            "project_code": code,
        }
        run_id = self._create_run_record(
            project_code=code,
            asset=asset,
            total_rows=len(rows),
            run_options=run_options,
        )
        runner = BatchRunner(run_id)
        task = asyncio.create_task(
            self._execute_column_translate(
                run_id=run_id,
                rows=rows,
                text_column=text_column,
                system_prompt=resolved_system_prompt,
                src_path=src_path,
                sheets=resolved_sheets,
                header_row=header_row,
                has_sheets=has_sheets,
                runner=runner,
            )
        )
        self._start_background(run_id, task, runner)
        return {
            "run_id": run_id,
            "status": "running",
            "total_rows": len(rows),
            "estimated_seconds": max(len(rows) * 3, 1),
            "module": "translate",
        }

    def start_fullfile_run(
        self,
        asset_id: str,
        system_prompt: str | None,
        project_code: str | None,
        header_row: int,
        sheets: list[str] | None,
        exclude_columns: list[str],
        translate_header: bool,
    ) -> dict[str, Any]:
        code, asset, src_path, resolved_sheets, sheet_count = self._start_run_context(
            asset_id=asset_id,
            project_code=project_code,
            header_row=header_row,
            sheets=sheets,
        )

        rows: list[dict[str, Any]] = []
        excluded = {str(col).strip() for col in exclude_columns or []}
        has_sheets = sheet_count > 0

        for sheet_name in resolved_sheets:
            df = load_dataframe(src_path, header_row=header_row, sheet_name=self._resolve_sheet_param(sheet_name, has_sheets)).fillna("")
            for row_idx, row in df.iterrows():
                for col in df.columns:
                    col_key = str(col)
                    if col_key in excluded:
                        continue
                    text = row[col]
                    if not isinstance(text, str):
                        text = str(text)
                    if not text.strip():
                        continue
                    rows.append(
                        {
                            "sheet": sheet_name,
                            "row_id": row_idx,
                            "col_key": col_key,
                            "context_key": self._build_context_key(sheet_name, row_idx, col_key),
                            "text": text,
                        }
                    )

            if translate_header:
                for col in df.columns:
                    col_key = str(col)
                    if col_key in excluded:
                        continue
                    rows.append(
                        {
                            "sheet": sheet_name,
                            "row_id": "__header__",
                            "col_key": col_key,
                            "context_key": self._build_context_key(sheet_name, "__header__", col_key),
                            "text": col_key,
                        }
                    )

        if not rows:
            raise ValueError("INVALID_FILE")

        run_options = {
            "mode": "fullfile",
            "text_column": "",
            "context_column": None,
            "system_prompt": system_prompt or DEFAULT_TRANSLATE_SYSTEM_PROMPT,
            "header_row": header_row,
            "sheets": resolved_sheets,
            "translate_header": translate_header,
            "src_path": str(src_path),
            "project_code": code,
        }
        run_id = self._create_run_record(
            project_code=code,
            asset=asset,
            total_rows=len(rows),
            run_options=run_options,
        )
        runner = BatchRunner(run_id)
        task = asyncio.create_task(
            self._execute_fullfile_translate(
                run_id=run_id,
                rows=rows,
                src_path=src_path,
                sheets=resolved_sheets,
                header_row=header_row,
                has_sheets=has_sheets,
                translate_header=translate_header,
                system_prompt=system_prompt or DEFAULT_TRANSLATE_SYSTEM_PROMPT,
                runner=runner,
            )
        )
        self._start_background(run_id, task, runner)
        return {
            "run_id": run_id,
            "status": "running",
            "total_rows": len(rows),
            "estimated_seconds": max(len(rows) * 3, 1),
            "module": "translate",
        }

    async def _execute_column_translate(
        self,
        run_id: str,
        rows: list[dict[str, Any]],
        text_column: str,
        system_prompt: str,
        src_path: Path,
        sheets: list[str],
        header_row: int,
        has_sheets: bool,
        runner: BatchRunner,
    ) -> None:
        client: LLMClient | None = None
        try:
            client = self._create_client()

            async def process_fn(row: dict, idx: int) -> tuple[str, str]:
                user_prompt = (
                    f"[Context Info]\n{row.get('context', '')}\n\n"
                    f"[Text to Translate]\n{row.get('text', '')}"
                )
                content = await client.send(system_prompt=system_prompt, user_prompt=user_prompt)
                parsed = parse_translation_response(content)
                return parsed, "success"

            async def save_fn(idx: int, row: dict, result: str, status: str) -> None:
                record_id = f"{run_id}-{idx + 1:05d}"
                self.db.execute(
                    """
                    INSERT OR REPLACE INTO translation_records
                    (record_id, run_id, row_index, source_text, context_text, translated_text, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        run_id,
                        idx + 1,
                        row.get("text", ""),
                        row.get("context_key", ""),
                        result,
                        status,
                        _utc_now(),
                    ),
                )

            await runner.run(rows=rows, process_fn=process_fn, save_fn=save_fn)
            status_row = self.db.fetchone("SELECT status FROM runs WHERE run_id=?", (run_id,))
            final_status = str(status_row["status"]) if status_row else "failed"
            if final_status == "failed":
                if runner.is_cancel_requested():
                    self.db.execute(
                        "UPDATE runs SET error_summary=?, completed_at=? WHERE run_id=?",
                        ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
                    )
                return
            output_path = self._generate_column_output(
                run_id=run_id,
                src_path=src_path,
                sheets=sheets,
                text_column=text_column,
                header_row=header_row,
                has_sheets=has_sheets,
            )
            self.db.execute(
                "UPDATE runs SET output_stored_path=? WHERE run_id=?",
                (str(output_path), run_id),
            )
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
        finally:
            await self._release_client(client)
            self.tasks.pop(run_id, None)
            self.runners.pop(run_id, None)

    async def _execute_fullfile_translate(
        self,
        run_id: str,
        rows: list[dict[str, Any]],
        src_path: Path,
        sheets: list[str],
        header_row: int,
        has_sheets: bool,
        translate_header: bool,
        system_prompt: str,
        runner: BatchRunner,
    ) -> None:
        client: LLMClient | None = None
        try:
            _ = translate_header  # reserved for explicit behavior path consistency
            client = self._create_client()

            async def process_fn(row: dict, idx: int) -> tuple[str, str]:
                if not row.get("text"):
                    return "", "success"
                content = await client.send(
                    system_prompt=system_prompt,
                    user_prompt=f"[Text to Translate]\n{row.get('text', '')}",
                )
                return parse_translation_response(content), "success"

            async def save_fn(idx: int, row: dict, result: str, status: str) -> None:
                record_id = f"{run_id}-{idx + 1:05d}"
                self.db.execute(
                    """
                    INSERT OR REPLACE INTO translation_records
                    (record_id, run_id, row_index, source_text, context_text, translated_text, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        run_id,
                        idx + 1,
                        row.get("text", ""),
                        row.get("context_key", ""),
                        result,
                        status,
                        _utc_now(),
                    ),
                )

            await runner.run(rows=rows, process_fn=process_fn, save_fn=save_fn)
            status_row = self.db.fetchone("SELECT status FROM runs WHERE run_id=?", (run_id,))
            final_status = str(status_row["status"]) if status_row else "failed"
            if final_status == "failed":
                if runner.is_cancel_requested():
                    self.db.execute(
                        "UPDATE runs SET error_summary=?, completed_at=? WHERE run_id=?",
                        ("작업이 사용자 요청으로 중지되었습니다.", _utc_now(), run_id),
                    )
                return
            output_path = self._generate_fullfile_output(
                run_id=run_id,
                src_path=src_path,
                sheets=sheets,
                header_row=header_row,
                has_sheets=has_sheets,
                translate_header=translate_header,
            )
            self.db.execute(
                "UPDATE runs SET output_stored_path=? WHERE run_id=?",
                (str(output_path), run_id),
            )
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
        finally:
            await self._release_client(client)
            self.tasks.pop(run_id, None)
            self.runners.pop(run_id, None)

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone(
            "SELECT status, project_code FROM runs WHERE run_id=? AND module='translate'",
            (run_id,),
        )
        if not run:
            raise ValueError("SERVER_ERROR")

        runner = self.runners.get(run_id)
        task = self.tasks.get(run_id)
        if str(run["status"]) == "running" and (runner or task):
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
                    "translate",
                )

        return self.get_status(run_id)

    def _generate_column_output(
        self,
        run_id: str,
        src_path: Path,
        sheets: list[str],
        text_column: str,
        header_row: int,
        has_sheets: bool,
    ) -> Path:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")

        records = self.db.fetchall(
            "SELECT row_index, source_text, context_text, translated_text FROM translation_records WHERE run_id=? ORDER BY row_index",
            (run_id,),
        )
        translated_map = {}
        for r in records:
            if r["status"] != "success":
                continue
            translated_map[str(r["context_text"])] = r["translated_text"]

        now = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        project_code = (run["project_code"] or "quick").upper()
        if run["project_code"]:
            target_dir = self.project_service.project_dir(run["project_code"]) / "outputs"
        else:
            target_dir = PATHS.temp_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        output_path = target_dir / f"translate_{run_id}_{project_code}_{now}.xlsx"

        wb = Workbook()
        created = False
        for sheet_name in sheets:
            df = load_dataframe(src_path, header_row=header_row, sheet_name=self._resolve_sheet_param(sheet_name, has_sheets)).fillna("")
            ws = wb.active if not created else wb.create_sheet(title=sheet_name)
            if not created:
                ws.title = sheet_name if sheet_name != "0" else "Sheet1"
                created = True

            ws.append([str(col) for col in df.columns])
            for row_idx, row in df.iterrows():
                row_data = [row[col] for col in df.columns]
                translation_key = self._build_context_key(sheet_name, row_idx, str(text_column))
                translated = translated_map.get(translation_key, "")
                row_data.append(translated)
                ws.append(row_data)

        wb.save(output_path)
        return output_path

    @staticmethod
    def _parse_context_key(context_key: str) -> tuple[str, str | int, str]:
        parts = context_key.rsplit(":", 2)
        if len(parts) != 3:
            return "", 0, ""
        sheet_name, row_id, col_key = parts
        try:
            row_idx = int(row_id)
        except ValueError:
            row_idx = row_id
        return str(sheet_name), row_idx, str(col_key)

    def _infer_column_text_column(self, run_id: str) -> str:
        rows = self.db.fetchall(
            """
            SELECT context_text
            FROM translation_records
            WHERE run_id=?
            ORDER BY row_index
            """,
            (run_id,),
        )
        for r in rows:
            _, row_id, col_key = self._parse_context_key(r["context_text"])
            if isinstance(row_id, int) and col_key:
                return col_key
        return ""

    def _resolve_output_mode(self, run_id: str, default_mode: str = "column") -> str:
        options = self._load_run_options(run_id)
        mode = str(options.get("mode", default_mode)).lower()
        if mode in {"column", "fullfile"}:
            return mode
        legacy = self.db.fetchone(
            "SELECT 1 FROM translation_records WHERE run_id=? AND context_text LIKE ? LIMIT 1",
            (run_id, "%:__header__:%"),
        )
        if legacy:
            return "fullfile"
        return default_mode

    def _generate_fullfile_output(
        self,
        run_id: str,
        src_path: Path,
        sheets: list[str],
        header_row: int,
        has_sheets: bool,
        translate_header: bool,
    ) -> Path:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")

        records = self.db.fetchall(
            "SELECT row_index, context_text, translated_text, status FROM translation_records WHERE run_id=? ORDER BY row_index",
            (run_id,),
        )
        translated_map: dict[str, str] = {}
        for r in records:
            if r["status"] != "success":
                continue
            translated_map[str(r["context_text"])] = r["translated_text"]

        now = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        project_code = (run["project_code"] or "quick").upper()
        if run["project_code"]:
            target_dir = self.project_service.project_dir(run["project_code"]) / "outputs"
        else:
            target_dir = PATHS.temp_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        output_path = target_dir / f"translate_full_{run_id}_{project_code}_{now}.xlsx"

        wb = Workbook()
        created = False
        for sheet_name in sheets:
            df = load_dataframe(src_path, header_row=header_row, sheet_name=self._resolve_sheet_param(sheet_name, has_sheets)).fillna("")
            ws = wb.active if not created else wb.create_sheet(title=sheet_name)
            if not created:
                ws.title = sheet_name if sheet_name != "0" else "Sheet1"
                created = True

            headers = []
            for col in df.columns:
                col_key = str(col)
                headers.append(
                    translated_map.get(
                        self._build_context_key(sheet_name, "__header__", col_key),
                        col_key,
                    )
                    if translate_header
                    else col_key
                )
            ws.append(headers)
            for row_idx, row in df.iterrows():
                row_data = []
                for col in df.columns:
                    cell_key = self._build_context_key(sheet_name, row_idx, str(col))
                    if cell_key in translated_map:
                        row_data.append(translated_map[cell_key])
                    else:
                        row_data.append(row[col])
                ws.append(row_data)
        wb.save(output_path)
        return output_path

    def _elapsed_seconds(self, started_at: str | None, completed_at: str | None) -> int:
        if not started_at:
            return 0
        start = _parse_utc(started_at)
        end = _parse_utc(completed_at) if completed_at else datetime.now(timezone.utc)
        return max(int((end - start).total_seconds()), 0)

    def get_status(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=? AND module='translate'", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")
        elapsed = self._elapsed_seconds(run["started_at"], run["completed_at"])
        processed = int(run["processed_rows"] or 0)
        total = int(run["total_rows"] or 0)
        remaining = 0
        if run["status"] == "running" and processed > 0 and elapsed > 0 and total > processed:
            remaining = int((elapsed / processed) * (total - processed))
        return {
            "run_id": run["run_id"],
            "status": run["status"],
            "total_rows": total,
            "processed_rows": processed,
            "success_rows": int(run["success_rows"] or 0),
            "failed_rows": int(run["failed_rows"] or 0),
            "elapsed_seconds": elapsed,
            "estimated_remaining_seconds": remaining,
            "output_path": run["output_stored_path"] or None,
            "error_summary": run["error_summary"] or "",
            "module": run["module"] or "translate",
            "project_code": run["project_code"] or None,
            "started_at": run["started_at"] or None,
            "progress": int(processed / total * 100) if total else 0,
        }

    def get_preview(self, run_id: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.fetchall(
            """
            SELECT row_index, source_text, context_text, translated_text, status
            FROM translation_records
            WHERE run_id=?
            ORDER BY row_index
            LIMIT ?
            """,
            (run_id, max(1, limit)),
        )
        return [dict(r) for r in rows]

    def retry_failed(self, run_id: str) -> dict[str, Any]:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=? AND module='translate'", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")
        failed_rows = self.db.fetchall(
            """
            SELECT record_id, row_index, source_text, context_text
            FROM translation_records
            WHERE run_id=? AND status='failed'
            ORDER BY row_index
            """,
            (run_id,),
        )
        if not failed_rows:
            return {"run_id": run_id, "status": "completed", "retried_count": 0}

        self.db.execute(
            "UPDATE runs SET status='running', completed_at=NULL, error_summary='' WHERE run_id=?",
            (run_id,),
        )

        task = asyncio.create_task(self._retry_failed_rows(run_id, [dict(r) for r in failed_rows]))
        self.tasks[run_id] = task
        return {"run_id": run_id, "status": "running", "retried_count": len(failed_rows)}

    async def _retry_failed_rows(self, run_id: str, rows: list[dict[str, Any]]) -> None:
        client: LLMClient | None = None
        try:
            run = self.db.fetchone("SELECT * FROM runs WHERE run_id=?", (run_id,))
            if not run:
                raise ValueError("SERVER_ERROR")

            options = self._load_run_options(run_id)
            mode = self._resolve_output_mode(run_id)
            system_prompt = str(options.get("system_prompt", DEFAULT_TRANSLATE_SYSTEM_PROMPT))
            header_row = int(options.get("header_row", 1))
            text_column = str(options.get("text_column", ""))
            if not text_column:
                text_column = self._infer_column_text_column(run_id)
            context_column = str(options.get("context_column", "")).strip()
            translate_header = bool(options.get("translate_header", False))
            sheets = [str(s).strip() for s in options.get("sheets", []) if str(s).strip()]

            src_path = Path(run["input_stored_path"])
            if not src_path.exists():
                raise ValueError("INVALID_FILE")

            has_sheets = len(get_sheet_names(src_path)) > 0
            if not sheets:
                sheets = self._resolve_sheets(src_path, None)

            # reuse original header validation to avoid silent drift
            for sheet_name in sheets:
                validate_header_row(
                    src_path,
                    header_row=header_row,
                    sheet_name=self._resolve_sheet_param(sheet_name, has_sheets),
                )

            sheet_cache: dict[str, Any] = {}

            def load_sheet_df(sheet_name: str) -> Any:
                if sheet_name not in sheet_cache:
                    sheet_cache[sheet_name] = load_dataframe(
                        src_path,
                        header_row=header_row,
                        sheet_name=self._resolve_sheet_param(sheet_name, has_sheets),
                    ).fillna("")
                return sheet_cache[sheet_name]

            client = self._create_client()
            for item in rows:
                try:
                    row_source = item.get("source_text", "")
                    user_prompt = f"[Text to Translate]\n{row_source}"
                    if mode == "column" and context_column:
                        sheet_name, row_id, _ = self._parse_context_key(item.get("context_text", ""))
                        if isinstance(row_id, int):
                            try:
                                df = load_sheet_df(sheet_name)
                                columns = list(df.columns)
                                context_col = self._find_column(columns, context_column)
                                if context_col is not None and row_id in df.index:
                                    item_context = str(df.loc[row_id].get(context_col, ""))
                                    if item_context.strip():
                                        user_prompt = (
                                            f"[Context Info]\n{item_context}\n\n"
                                            f"[Text to Translate]\n{row_source}"
                                        )
                            except Exception:
                                pass

                    result = await client.send(system_prompt=system_prompt, user_prompt=user_prompt)
                    parsed = parse_translation_response(result)
                    self.db.execute(
                        """
                        UPDATE translation_records
                        SET translated_text=?, status='success', created_at=?
                        WHERE record_id=?
                        """,
                        (parsed, _utc_now(), item["record_id"]),
                    )
                except Exception as exc:  # noqa: BLE001
                    self.db.execute(
                        "UPDATE translation_records SET translated_text=?, status='failed', created_at=? WHERE record_id=?",
                        (str(exc), _utc_now(), item["record_id"]),
                    )

            if mode == "fullfile":
                output_path = self._generate_fullfile_output(
                    run_id=run_id,
                    src_path=src_path,
                    sheets=sheets,
                    header_row=header_row,
                    has_sheets=has_sheets,
                    translate_header=translate_header,
                )
            else:
                output_path = self._generate_column_output(
                    run_id=run_id,
                    src_path=src_path,
                    sheets=sheets,
                    text_column=text_column,
                    header_row=header_row,
                    has_sheets=has_sheets,
                )
            self.db.execute(
                "UPDATE runs SET output_stored_path=? WHERE run_id=?",
                (str(output_path), run_id),
            )

            summary = self.db.fetchone(
                """
                SELECT
                  COUNT(1) AS total_rows,
                  SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) AS success_rows,
                  SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed_rows
                FROM translation_records
                WHERE run_id=?
                """,
                (run_id,),
            )
            total = int(summary["total_rows"] or 0)
            success = int(summary["success_rows"] or 0)
            failed = int(summary["failed_rows"] or 0)
            self.db.execute(
                """
                UPDATE runs
                SET status='completed', processed_rows=?, success_rows=?, failed_rows=?, completed_at=?
                WHERE run_id=?
                """,
                (total, success, failed, _utc_now(), run_id),
            )
        except Exception as exc:  # noqa: BLE001
            self.db.execute(
                "UPDATE runs SET status='failed', error_summary=?, completed_at=? WHERE run_id=?",
                (str(exc), _utc_now(), run_id),
            )
        finally:
            await self._release_client(client)
            self.tasks.pop(run_id, None)

    def _generate_output_file(self, run_id: str) -> Path:
        run = self.db.fetchone("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")
        input_path = Path(run["input_stored_path"])
        if not input_path.exists():
            raise ValueError("INVALID_FILE")
        options = self._load_run_options(run_id)
        mode = self._resolve_output_mode(run_id)
        header_row = int(options.get("header_row", 1))
        sheets = [str(s).strip() for s in options.get("sheets", []) if str(s).strip()]
        if not sheets:
            sheets = self._resolve_sheets(input_path, None)
        has_sheets = len(get_sheet_names(input_path)) > 0

        if mode == "fullfile":
            return self._generate_fullfile_output(
                run_id=run_id,
                src_path=input_path,
                sheets=sheets,
                header_row=header_row,
                has_sheets=has_sheets,
                translate_header=bool(options.get("translate_header", False)),
            )

        return self._generate_column_output(
            run_id=run_id,
            src_path=input_path,
            sheets=sheets,
            text_column=str(options.get("text_column", "")).strip() or self._infer_column_text_column(run_id),
            header_row=header_row,
            has_sheets=has_sheets,
        )

    def get_download_path(self, run_id: str) -> Path:
        run = self.db.fetchone("SELECT output_stored_path FROM runs WHERE run_id=? AND module='translate'", (run_id,))
        if not run:
            raise ValueError("SERVER_ERROR")
        path = Path(run["output_stored_path"] or "")
        if not path.exists():
            path = self._generate_output_file(run_id)
            self.db.execute("UPDATE runs SET output_stored_path=? WHERE run_id=?", (str(path), run_id))
        return path
