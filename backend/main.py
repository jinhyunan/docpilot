import asyncio
import socket
import threading
from contextlib import asynccontextmanager, suppress
import webbrowser
from pathlib import Path
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config import PATHS, ensure_runtime_dirs
from models.database import init_db


def find_available_port(start: int = 17580, end: int = 17589) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("사용 가능한 포트가 없습니다.")


def create_app() -> FastAPI:
    ensure_runtime_dirs()
    init_db(PATHS.db_path)
    from routers import analyze, files, projects, review, runs, settings, translate, write
    from routers.translate import service as translate_service
    from services.analyze_service import analyze_service
    from services.write_service import write_service

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield

        service_tasks: list[asyncio.Task] = []
        for svc in (analyze_service, write_service, translate_service):
            service_tasks.extend(list(getattr(svc, "tasks", {}).values()))

        if service_tasks:
            for task in service_tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*service_tasks, return_exceptions=True)

        for svc in (analyze_service, write_service, translate_service):
            closer = getattr(svc, "close", None)
            if callable(closer):
                with suppress(Exception):
                    result = closer()
                    if asyncio.iscoroutine(result):
                        await result

    app = FastAPI(title="DocPilot", docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.exception_handler(HTTPException)
    async def http_error_handler(_: Request, exc: HTTPException):
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            payload = {
                "error_code": exc.detail.get("error_code"),
                "message": exc.detail.get("message", "요청 처리 중 문제가 발생했습니다."),
            }
            return JSONResponse(status_code=exc.status_code, content=payload)
        return JSONResponse(status_code=exc.status_code, content={"message": str(exc.detail)})
    app.include_router(settings.router, prefix="/api/settings", tags=["settings"])
    app.include_router(files.router, prefix="/api/files", tags=["files"])
    app.include_router(translate.router, prefix="/api/translate", tags=["translate"])
    app.include_router(analyze.router, prefix="/api/analyze", tags=["analyze"])
    app.include_router(review.router, prefix="/api/review", tags=["review"])
    app.include_router(projects.router, prefix="/api/projects", tags=["projects"])
    app.include_router(runs.router, prefix="/api/runs", tags=["runs"])
    app.include_router(write.router, prefix="/api/write", tags=["write"])

    static_assets = PATHS.static_dir / "assets"
    if static_assets.exists():
        app.mount("/assets", StaticFiles(directory=str(static_assets)), name="assets")

    @app.get("/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        if not PATHS.static_dir.exists():
            return JSONResponse(
                status_code=200,
                content={"message": "Frontend static files are not built yet."},
            )
        static_root = PATHS.static_dir.resolve()
        normalized_path = full_path.strip("/").replace("\\", "/")
        candidate = (static_root / normalized_path).resolve()
        try:
            candidate.relative_to(static_root)
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})

        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(static_root / "index.html")

    return app


app = create_app()


def main() -> None:
    port = find_available_port()
    url = f"http://127.0.0.1:{port}"
    print(f"DocPilot server started: {url}")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
