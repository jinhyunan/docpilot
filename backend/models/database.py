import sqlite3
import threading
from pathlib import Path
from typing import Any


class Database:
    def __init__(self, db_path: Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._conn() as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS settings (
                        id INTEGER PRIMARY KEY DEFAULT 1,
                        base_url TEXT NOT NULL DEFAULT '',
                        model_id TEXT NOT NULL DEFAULT '',
                        user_email TEXT DEFAULT '',
                        default_prompt_template TEXT DEFAULT '',
                        last_module TEXT DEFAULT 'translate',
                        last_project_code TEXT DEFAULT '',
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS projects (
                        project_code TEXT PRIMARY KEY,
                        project_name TEXT DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'draft',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        last_module TEXT DEFAULT ''
                    );

                    CREATE TABLE IF NOT EXISTS runs (
                        run_id TEXT PRIMARY KEY,
                        project_code TEXT,
                        module TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'ready',
                        total_rows INTEGER DEFAULT 0,
                        processed_rows INTEGER DEFAULT 0,
                        success_rows INTEGER DEFAULT 0,
                        failed_rows INTEGER DEFAULT 0,
                        input_filename TEXT DEFAULT '',
                        input_stored_path TEXT DEFAULT '',
                        output_stored_path TEXT DEFAULT '',
                        started_at TEXT,
                        completed_at TEXT,
                        created_at TEXT NOT NULL,
                        error_summary TEXT DEFAULT ''
                    );

                    CREATE TABLE IF NOT EXISTS analysis_records (
                        record_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL,
                        project_code TEXT NOT NULL,
                        row_index INTEGER NOT NULL,
                        display_label TEXT DEFAULT '',
                        source_data TEXT NOT NULL,
                        analysis_result TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'success',
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS translation_records (
                        record_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL,
                        row_index INTEGER NOT NULL,
                        source_text TEXT NOT NULL,
                        context_text TEXT DEFAULT '',
                        translated_text TEXT DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'success',
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS assets (
                        asset_id TEXT PRIMARY KEY,
                        project_code TEXT DEFAULT '',
                        filename TEXT NOT NULL,
                        stored_path TEXT NOT NULL,
                        file_type TEXT NOT NULL,
                        columns_json TEXT NOT NULL,
                        row_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS write_records (
                        record_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL,
                        project_code TEXT NOT NULL,
                        row_index INTEGER NOT NULL,
                        source_data TEXT NOT NULL,
                        display_label TEXT DEFAULT '',
                        proposed_deviation TEXT DEFAULT '',
                        reason_for_deviation TEXT DEFAULT '',
                        revised_wording TEXT DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'success',
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (run_id) REFERENCES runs(run_id)
                    );
                    """
                )
                self._ensure_schema_compatibility(conn)
                conn.commit()

    @staticmethod
    def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _column_exists(conn: sqlite3.Connection, table_name: str, column_name: str) -> bool:
        pragma = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        return any(r[1] == column_name for r in pragma)

    def _ensure_schema_compatibility(self, conn: sqlite3.Connection) -> None:
        if self._table_exists(conn, "analysis_records") and not self._column_exists(
            conn,
            "analysis_records",
            "display_label",
        ):
            conn.execute("ALTER TABLE analysis_records ADD COLUMN display_label TEXT DEFAULT ''")

        if not self._table_exists(conn, "write_records"):
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS write_records (
                    record_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    project_code TEXT NOT NULL,
                    row_index INTEGER NOT NULL,
                    source_data TEXT NOT NULL,
                    display_label TEXT DEFAULT '',
                    proposed_deviation TEXT DEFAULT '',
                    reason_for_deviation TEXT DEFAULT '',
                    revised_wording TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'success',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(run_id)
                )
                """
            )

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        with self._lock:
            with self._conn() as conn:
                conn.execute(sql, params)
                conn.commit()

    def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        with self._lock:
            with self._conn() as conn:
                conn.executemany(sql, rows)
                conn.commit()

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self._lock:
            with self._conn() as conn:
                cur = conn.execute(sql, params)
                return cur.fetchone()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            with self._conn() as conn:
                cur = conn.execute(sql, params)
                return cur.fetchall()


DB: Database | None = None


def init_db(db_path: Path) -> Database:
    global DB
    DB = Database(db_path)
    return DB


def get_db() -> Database:
    if DB is None:
        raise RuntimeError("Database is not initialized.")
    return DB
