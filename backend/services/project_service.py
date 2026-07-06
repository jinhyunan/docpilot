from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from config import PATHS
from models.database import get_db
from utils.file_parser import get_sheet_names, preview_rows

PROJECT_CODE_RE = re.compile(r"^[A-Za-z0-9]{4}$")


class ProjectService:
    def __init__(self):
        self.db = get_db()

    def normalize_project_code(self, project_code: str | None) -> str:
        if not project_code:
            return ""
        code = project_code.strip().upper()
        if not PROJECT_CODE_RE.match(code):
            raise ValueError("프로젝트 코드는 영문/숫자 4글자여야 합니다.")
        return code

    def validate_project_code(self, project_code: str) -> str:
        return self.normalize_project_code(project_code)

    def project_dir(self, project_code: str) -> Path:
        code = self.normalize_project_code(project_code)
        root = PATHS.projects_dir / code
        (root / "inputs").mkdir(parents=True, exist_ok=True)
        (root / "outputs").mkdir(parents=True, exist_ok=True)
        (root / "exports").mkdir(parents=True, exist_ok=True)
        return root

    def build_upload_path(self, filename: str, project_code: str = "") -> Path:
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        stem = Path(filename).stem
        suffix = Path(filename).suffix.lower()
        if project_code:
            return self.project_dir(project_code) / "inputs" / f"{stem}_{ts}{suffix}"
        PATHS.temp_dir.mkdir(parents=True, exist_ok=True)
        return PATHS.temp_dir / f"{stem}_{ts}{suffix}"

    def upsert_project(
        self,
        project_code: str,
        project_name: str = "",
        status: str = "draft",
        last_module: str = "",
    ) -> None:
        code = self.normalize_project_code(project_code)
        now = datetime.utcnow().isoformat()
        row = self.db.fetchone("SELECT project_code FROM projects WHERE project_code=?", (code,))
        if row:
            self.db.execute(
                """
                UPDATE projects
                SET project_name=COALESCE(NULLIF(?, ''), project_name),
                    status=?,
                    updated_at=?,
                    last_module=?
                WHERE project_code=?
                """,
                (project_name, status, now, last_module, code),
            )
        else:
            self.db.execute(
                """
                INSERT INTO projects(project_code, project_name, status, created_at, updated_at, last_module)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (code, project_name, status, now, now, last_module),
            )
        self.project_dir(code)
        self._sync_project_json(code)

    def update_project_status(self, project_code: str, status: str, last_module: str) -> None:
        code = self.normalize_project_code(project_code)
        now = datetime.utcnow().isoformat()
        self.db.execute(
            "UPDATE projects SET status=?, updated_at=?, last_module=? WHERE project_code=?",
            (status, now, last_module, code),
        )
        self._sync_project_json(code)

    def _sync_project_json(self, project_code: str) -> None:
        row = self.db.fetchone("SELECT * FROM projects WHERE project_code=?", (project_code,))
        if not row:
            return
        payload = dict(row)
        path = self.project_dir(project_code) / "project.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def register_file_asset(
        self,
        filename: str,
        stored_path: Path,
        columns: list[str],
        row_count: int,
        file_type: str,
        project_code: str = "",
    ) -> dict[str, Any]:
        asset_id = f"file_{uuid.uuid4().hex[:8]}"
        now = datetime.utcnow().isoformat()
        self.db.execute(
            """
            INSERT INTO assets(asset_id, project_code, filename, stored_path, file_type, columns_json, row_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset_id,
                project_code,
                filename,
                str(stored_path),
                file_type,
                json.dumps(columns, ensure_ascii=False),
                row_count,
                now,
            ),
        )
        return {
            "asset_id": asset_id,
            "filename": filename,
            "stored_path": str(stored_path),
            "columns": columns,
            "row_count": row_count,
            "file_type": file_type,
        }

    def get_asset(self, asset_id: str) -> dict[str, Any] | None:
        row = self.db.fetchone("SELECT * FROM assets WHERE asset_id=?", (asset_id,))
        if not row:
            return None
        data = dict(row)
        data["columns"] = json.loads(data.get("columns_json", "[]"))
        return data

    def get_file_preview(
        self,
        asset_id: str,
        rows: int = 5,
        *,
        sheet_name: str | int | None = None,
        header_row: int = 1,
    ) -> dict[str, Any] | None:
        asset = self.get_asset(asset_id)
        if not asset:
            return None
        path = Path(asset["stored_path"])
        if not path.exists():
            return None

        try:
            sheet_names = get_sheet_names(path)
        except Exception:
            sheet_names = []
        active_sheet = sheet_name if sheet_name is not None else (sheet_names[0] if sheet_names else 0)
        preview = preview_rows(path, rows=rows, sheet_name=active_sheet, header_row=header_row)
        preview["sheet_names"] = sheet_names
        preview["active_sheet"] = str(active_sheet) if sheet_names else ""
        preview["header_row"] = header_row
        return preview

    def set_file_header(
        self,
        asset_id: str,
        header_row: int,
        sheet_name: str | int | None = None,
    ) -> dict[str, Any] | None:
        asset = self.get_asset(asset_id)
        if not asset:
            return None
        path = Path(asset["stored_path"])
        if not path.exists():
            return None
        sheet_names = get_sheet_names(path)
        active_sheet = sheet_name if sheet_name is not None else (sheet_names[0] if sheet_names else 0)
        columns, row_count = self._load_columns(path, header_row=header_row, sheet_name=active_sheet)
        self.db.execute(
            "UPDATE assets SET columns_json=?, row_count=? WHERE asset_id=?",
            (json.dumps(columns, ensure_ascii=False), int(row_count), asset_id),
        )
        return {
            "asset_id": asset_id,
            "filename": asset["filename"],
            "stored_path": asset["stored_path"],
            "columns": columns,
            "row_count": row_count,
            "file_type": asset["file_type"],
            "sheet_names": sheet_names,
            "active_sheet": str(active_sheet) if sheet_names else "",
            "default_header_row": header_row,
            "preview": self.get_file_preview(
                asset_id=asset_id,
                rows=min(15, max(1, row_count or 1)),
                sheet_name=active_sheet,
                header_row=header_row,
            ),
        }

    @staticmethod
    def _load_columns(path: Path, header_row: int, sheet_name: str | int) -> tuple[list[str], int]:
        from utils.file_parser import list_columns_and_count

        return list_columns_and_count(path, header_row=header_row, sheet_name=sheet_name)

    def list_projects(self) -> list[dict[str, Any]]:
        rows = self.db.fetchall(
            """
            SELECT p.project_code, p.project_name, p.status, p.last_module, p.updated_at,
                   (SELECT COUNT(1) FROM runs r WHERE r.project_code = p.project_code) AS run_count
            FROM projects p
            ORDER BY p.updated_at DESC
            """
        )
        return [dict(r) for r in rows]

    def get_project_detail(self, project_code: str) -> dict[str, Any] | None:
        code = self.normalize_project_code(project_code)
        row = self.db.fetchone("SELECT * FROM projects WHERE project_code=?", (code,))
        if not row:
            return None
        runs = self.db.fetchall(
            """
            SELECT run_id, module, status, total_rows, processed_rows, success_rows, failed_rows,
                   input_filename, output_stored_path, created_at, started_at, completed_at
            FROM runs
            WHERE project_code=?
            ORDER BY created_at DESC
            LIMIT 20
            """,
            (code,),
        )
        payload = dict(row)
        payload["runs"] = [dict(r) for r in runs]
        return payload


project_service = ProjectService()
