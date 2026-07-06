import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    base_dir: Path
    data_dir: Path
    static_dir: Path
    config_dir: Path
    projects_dir: Path
    logs_dir: Path
    temp_dir: Path
    db_path: Path
    settings_path: Path
    secrets_path: Path
    encryption_key_path: Path


def _resolve_runtime_base() -> Path:
    """Where writable runtime state (data/, docpilot.db, secrets) lives.

    Frozen: next to the .exe so the user can see/back it up.
    Dev:    backend/ working directory.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _resolve_resource_base() -> Path:
    """Where read-only bundled resources (static/) live.

    Frozen: PyInstaller's extraction root (sys._MEIPASS). In onedir builds
    on PyInstaller 6.x this is `dist/<APP>/_internal/`, which is where the
    `static` data from DocPilot.spec is collected. Falls back to the exe's
    parent if _MEIPASS is not present.
    Dev: backend/ working directory.
    """
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def build_paths() -> AppPaths:
    runtime_base = _resolve_runtime_base()
    resource_base = _resolve_resource_base()
    data = runtime_base / "data"
    return AppPaths(
        base_dir=runtime_base,
        data_dir=data,
        static_dir=resource_base / "static",
        config_dir=data / "config",
        projects_dir=data / "projects",
        logs_dir=data / "logs",
        temp_dir=data / "temp",
        db_path=data / "docpilot.db",
        settings_path=data / "config" / "settings.json",
        secrets_path=data / "config" / "secrets.enc",
        encryption_key_path=data / "config" / "encryption.key",
    )


PATHS = build_paths()


DEFAULT_SETTINGS = {
    "base_url": "https://openrouter.ai/api/v1",
    "model_id": "openai/gpt-4o-mini",
    "user_email": "",
    "default_prompt_template": "",
    "last_module": "translate",
    "last_project_code": "",
    "updated_at": "",
}

DEFAULT_TRANSLATE_SYSTEM_PROMPT = (
    "You are a professional technical translator.\n"
    "Translate the text from the source language to the target language accurately.\n"
    "Maintain technical terminology and formatting.\n"
    "Return ONLY a raw JSON object: {\"translated_text\": \"...\"}.\n"
    "Do NOT use markdown code blocks.\n"
    "Do NOT echo the input text."
)

DEFAULT_ANALYZE_SYSTEM_PROMPT = (
    "You are an expert technical reviewer analyzing engineering specifications.\n"
    "For each item, provide a structured analysis including:\n"
    "1. Summary of the specification\n"
    "2. Key technical parameters identified\n"
    "3. Potential issues or deviations noted\n"
    "4. Recommendations\n\n"
    "Respond in Korean. Be concise but thorough."
)


def ensure_runtime_dirs() -> None:
    for path in [
        PATHS.data_dir,
        PATHS.config_dir,
        PATHS.projects_dir,
        PATHS.logs_dir,
        PATHS.temp_dir,
    ]:
        path.mkdir(parents=True, exist_ok=True)

