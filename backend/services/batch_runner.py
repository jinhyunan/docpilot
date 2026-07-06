import asyncio
from datetime import datetime, timezone
from typing import Awaitable, Callable

from models.database import get_db


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BatchRunner:
    def __init__(self, run_id: str, max_concurrency: int = 4):
        self.run_id = run_id
        self.db = get_db()
        self.is_cancelled = False
        self._max_concurrency = max(1, max_concurrency)
        self._active_tasks: list[asyncio.Task] = []
        # Representative error from the first failed row — used to populate
        # runs.error_summary so the UI has something better than "failed"
        # when an entire batch dies (e.g., FILTER_BLOCKED, EMPTY_CONTENT).
        self.last_error: str = ""

    async def _run_row(
        self,
        row: dict,
        row_index: int,
        process_fn: Callable[[dict, int], Awaitable[tuple[str, str]]],
        save_fn: Callable[[int, dict, str, str], Awaitable[None]],
        semaphore: asyncio.Semaphore,
        progress_lock: asyncio.Lock,
        counters: dict[str, int],
    ) -> None:
        async with semaphore:
            if self.is_cancelled:
                return
            status = "failed"
            result = ""
            try:
                result, status = await process_fn(row, row_index)
            except Exception as exc:  # noqa: BLE001
                status = "failed"
                result = str(exc)

            if status not in {"success", "failed", "skipped"}:
                status = "failed"

            try:
                await save_fn(row_index, row, result, status)
            except Exception as exc:  # noqa: BLE001
                status = "failed"
                result = str(exc)

            async with progress_lock:
                counters["processed"] += 1
                if status == "success":
                    counters["success"] += 1
                else:
                    counters["failed"] += 1
                    if not self.last_error and result:
                        self.last_error = result
                self.db.execute(
                    "UPDATE runs SET processed_rows=?, success_rows=?, failed_rows=? WHERE run_id=?",
                    (
                        counters["processed"],
                        counters["success"],
                        counters["failed"],
                        self.run_id,
                    ),
                )

    async def run(
        self,
        rows: list[dict],
        process_fn: Callable[[dict, int], Awaitable[tuple[str, str]]],
        save_fn: Callable[[int, dict, str, str], Awaitable[None]],
    ) -> tuple[int, int, int]:
        total = len(rows)
        self.db.execute(
            "UPDATE runs SET status='running', total_rows=?, started_at=COALESCE(started_at, ?) WHERE run_id=?",
            (total, _utc_now(), self.run_id),
        )

        counters = {"processed": 0, "success": 0, "failed": 0}
        progress_lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(self._max_concurrency)

        self._active_tasks = [
            asyncio.create_task(
                self._run_row(
                    row,
                    row_index=index,
                    process_fn=process_fn,
                    save_fn=save_fn,
                    semaphore=semaphore,
                    progress_lock=progress_lock,
                    counters=counters,
                )
            )
            for index, row in enumerate(rows)
            if not self.is_cancelled
        ]

        await asyncio.gather(*self._active_tasks, return_exceptions=True)
        self._active_tasks = []

        processed = counters["processed"]
        success = counters["success"]
        failed = counters["failed"]

        if self.is_cancelled:
            final_status = "failed"
        elif processed == 0 and total == 0:
            final_status = "completed"
        elif failed > 0 and success == 0:
            final_status = "failed"
        else:
            final_status = "completed"

        if final_status == "failed" and self.last_error:
            # Only overwrite when empty so service-level handlers can still
            # replace it with something richer afterwards.
            self.db.execute(
                "UPDATE runs SET status=?, completed_at=?, "
                "error_summary=CASE WHEN COALESCE(error_summary,'')='' THEN ? ELSE error_summary END "
                "WHERE run_id=?",
                (final_status, _utc_now(), self.last_error[:500], self.run_id),
            )
        else:
            self.db.execute(
                "UPDATE runs SET status=?, completed_at=? WHERE run_id=?",
                (final_status, _utc_now(), self.run_id),
            )
        return processed, success, failed

    def cancel(self) -> None:
        self.is_cancelled = True
        for task in self._active_tasks:
            task.cancel()

    def request_cancel(self) -> None:
        self.cancel()

    def is_cancel_requested(self) -> bool:
        return self.is_cancelled
