from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from models.database import get_db
from services.project_service import ProjectService
from utils.export import export_review_records_to_excel, export_review_records_to_pdf


class ReviewService:
    def __init__(self):
        self.db = get_db()
        self.project_service = ProjectService()

    def _parse_source(self, text: str) -> dict[str, Any]:
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def _build_display_label(
        self,
        source_data: dict[str, Any],
        row_index: int,
        fallback: str,
        db_display_label: Any,
    ) -> str:
        if isinstance(db_display_label, str):
            normalized = db_display_label.strip()
            if normalized:
                return normalized
        if not isinstance(source_data, dict):
            return f"Row {row_index}"
        display_label = source_data.get("display_label")
        if isinstance(display_label, str) and display_label.strip():
            return display_label.strip()
        if source_data.get("row_label"):
            return str(source_data.get("row_label"))
        if source_data.get("Clause/Ref"):
            return str(source_data.get("Clause/Ref"))
        return fallback or f"Row {row_index}"

    def _build_review_record(self, row: Any) -> dict[str, Any]:
        record_id = str(row["record_id"])
        row_index = int(row["row_index"])
        source_data = self._parse_source(str(row["source_data"]))
        db_label = row.get("display_label")
        return {
            "record_id": record_id,
            "row_index": row_index,
            "source_data": source_data,
            "analysis_result": str(row["analysis_result"] or ""),
            "status": str(row["status"] or "success"),
            "display_label": self._build_display_label(
                source_data,
                row_index,
                record_id,
                db_label,
            ),
        }

    def get_summary(self, project_code: str) -> dict[str, Any]:
        project = self.project_service.get_project_detail(project_code)
        if not project:
            raise ValueError("MISSING_REQUIRED:project_code")

        latest = self.db.fetchone(
            """
            SELECT run_id, completed_at
            FROM runs
            WHERE project_code=? AND module='analyze'
            ORDER BY completed_at DESC, created_at DESC
            LIMIT 1
            """,
            (project_code,),
        )
        total = self.db.fetchone(
            "SELECT COUNT(1) AS cnt FROM analysis_records WHERE project_code=?",
            (project_code,),
        )
        rows = self.db.fetchall(
            """
            SELECT record_id, row_index, source_data, analysis_result, status, COALESCE(display_label, '') AS display_label
            FROM analysis_records
            WHERE project_code=?
            ORDER BY row_index
            LIMIT 50
            """,
            (project_code,),
        )
        records = [
            self._build_review_record(row) for row in rows
        ]
        return {
            "project_code": project["project_code"],
            "project_name": project["project_name"],
            "run_id": latest["run_id"] if latest else None,
            "run_completed_at": latest["completed_at"] if latest else None,
            "total_records": int(total["cnt"] if total else 0),
            "records": records,
        }

    def get_records(
        self,
        project_code: str,
        page: int = 1,
        page_size: int = 50,
        status: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        self.project_service.normalize_project_code(project_code)
        where = ["project_code=?"]
        params: list[Any] = [project_code]
        if status:
            where.append("status=?")
            params.append(status)
        if search:
            where.append("(analysis_result LIKE ? OR source_data LIKE ? OR record_id LIKE ?)")
            token = f"%{search}%"
            params.extend([token, token, token])
        where_sql = " AND ".join(where)
        offset = max(page - 1, 0) * max(page_size, 1)

        total = self.db.fetchone(
            f"SELECT COUNT(1) AS cnt FROM analysis_records WHERE {where_sql}",
            tuple(params),
        )
        rows = self.db.fetchall(
            f"""
            SELECT record_id, row_index, source_data, analysis_result, status, COALESCE(display_label, '') AS display_label
            FROM analysis_records
            WHERE {where_sql}
            ORDER BY row_index
            LIMIT ? OFFSET ?
            """,
            tuple([*params, max(page_size, 1), offset]),
        )

        records = [self._build_review_record(row) for row in rows]
        return {
            "total_records": int(total["cnt"] if total else 0),
            "page": page,
            "page_size": page_size,
            "records": records,
        }

    def export(self, project_code: str, fmt: str, record_ids: list[str]) -> dict[str, Any]:
        project = self.project_service.get_project_detail(project_code)
        if not project:
            raise ValueError("MISSING_REQUIRED:project_code")
        if fmt not in {"excel", "pdf"}:
            raise ValueError("MISSING_REQUIRED:format")

        if record_ids:
            placeholders = ",".join("?" for _ in record_ids)
            rows = self.db.fetchall(
                f"""
                SELECT record_id, row_index, source_data, analysis_result, status, COALESCE(display_label, '') AS display_label
                FROM analysis_records
                WHERE project_code=? AND record_id IN ({placeholders})
                ORDER BY row_index
                """,
                tuple([project_code, *record_ids]),
            )
        else:
            rows = self.db.fetchall(
                """
                SELECT record_id, row_index, source_data, analysis_result, status, COALESCE(display_label, '') AS display_label
                FROM analysis_records
                WHERE project_code=?
                ORDER BY row_index
                """,
                (project_code,),
            )

        records = [self._build_review_record(row) for row in rows]
        if not records:
            raise ValueError("MISSING_REQUIRED:record_ids")

        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        export_dir = self.project_service.project_dir(project_code) / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)
        if fmt == "excel":
            file_name = f"review_{ts}_{project_code}.xlsx"
            path = export_review_records_to_excel(records, export_dir / file_name)
        else:
            file_name = f"review_{ts}_{project_code}.pdf"
            path = export_review_records_to_pdf(records, export_dir / file_name)
        return {
            "success": True,
            "file_path": str(path),
            "file_name": file_name,
            "total_records": len(records),
            "format": fmt,
        }


review_service = ReviewService()
