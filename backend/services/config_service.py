import json
from datetime import datetime
from typing import Any

from config import DEFAULT_SETTINGS, PATHS
from models.database import get_db
from services.llm_client import LLMClient
from utils.encryption import EncryptionService


class ConfigService:
    def __init__(self):
        self.db = get_db()
        self.settings_path = PATHS.settings_path
        self.encryption = EncryptionService(PATHS.encryption_key_path, PATHS.secrets_path)
        self._ensure_settings()

    def _ensure_settings(self) -> None:
        # Create settings.json with defaults only on first launch.
        if not self.settings_path.exists():
            payload = {**DEFAULT_SETTINGS, "updated_at": datetime.utcnow().isoformat()}
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        # Seed the settings row only when absent. On subsequent boots, leave
        # the DB row alone so JSON file contents can't clobber values written
        # by save_settings()/set_last_context() during the prior session.
        existing = self.db.fetchone("SELECT id FROM settings WHERE id=1")
        if existing is None:
            settings = self.load_settings()
            self.db.execute(
                """
                INSERT INTO settings
                (id, base_url, model_id, user_email, default_prompt_template, last_module, last_project_code, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    settings["base_url"],
                    settings["model_id"],
                    settings["user_email"],
                    settings["default_prompt_template"],
                    settings["last_module"],
                    settings["last_project_code"],
                    settings["updated_at"],
                ),
            )

    def load_settings(self) -> dict[str, Any]:
        if not self.settings_path.exists():
            return {**DEFAULT_SETTINGS, "updated_at": datetime.utcnow().isoformat()}
        data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        merged = {**DEFAULT_SETTINGS, **data}
        if not merged.get("updated_at"):
            merged["updated_at"] = datetime.utcnow().isoformat()
        return merged

    def _save_settings_json(self, payload: dict[str, Any]) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get_public_settings(self) -> dict[str, Any]:
        settings = self.load_settings()
        secrets = self.encryption.load_secrets()
        return {
            "base_url": settings["base_url"],
            "model_id": settings["model_id"],
            "user_email": settings["user_email"],
            "api_key_set": bool(secrets.get("api_key")),
            "default_prompt_template": settings.get("default_prompt_template", ""),
            "last_module": settings.get("last_module", "translate"),
            "last_project_code": settings.get("last_project_code", ""),
            "updated_at": settings.get("updated_at", ""),
        }

    def load_public_settings(self) -> dict[str, Any]:
        return self.get_public_settings()

    def save_settings(self, payload: dict[str, Any]) -> None:
        current = self.load_settings()
        api_key = (payload.get("api_key") or "").strip()

        # Only touch secrets.enc when the caller actually provided a new value.
        # The frontend form leaves the key field blank by default for safety,
        # so an empty submit means "leave the stored key alone".
        if api_key:
            self.encryption.save_secrets(api_key=api_key)

        merged = {
            "base_url": payload.get("base_url", current.get("base_url", "")),
            "model_id": payload.get("model_id", current.get("model_id", "")),
            "user_email": payload.get("user_email", current.get("user_email", "")),
            "default_prompt_template": payload.get(
                "default_prompt_template", current.get("default_prompt_template", "")
            ),
            "last_module": current.get("last_module", "translate"),
            "last_project_code": current.get("last_project_code", ""),
            "updated_at": datetime.utcnow().isoformat(),
        }
        self._save_settings_json(merged)
        self.db.execute(
            """
            INSERT INTO settings
            (id, base_url, model_id, user_email, default_prompt_template, last_module, last_project_code, updated_at)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                base_url=excluded.base_url,
                model_id=excluded.model_id,
                user_email=excluded.user_email,
                default_prompt_template=excluded.default_prompt_template,
                last_module=excluded.last_module,
                last_project_code=excluded.last_project_code,
                updated_at=excluded.updated_at
            """,
            (
                merged["base_url"],
                merged["model_id"],
                merged["user_email"],
                merged["default_prompt_template"],
                merged["last_module"],
                merged["last_project_code"],
                merged["updated_at"],
            ),
        )

    def get_runtime_credentials(self) -> dict[str, str]:
        settings = self.load_settings()
        secrets = self.encryption.load_secrets()
        return {
            "base_url": settings.get("base_url", ""),
            "model_id": settings.get("model_id", ""),
            "user_email": settings.get("user_email", ""),
            "api_key": secrets.get("api_key", ""),
        }

    async def test_connection(self) -> dict[str, Any]:
        creds = self.get_runtime_credentials()
        required = ["base_url", "model_id", "api_key"]
        for key in required:
            if not creds.get(key):
                return {
                    "success": False,
                    "message": f"{key}을(를) 입력해주세요.",
                    "error_code": "MISSING_REQUIRED",
                }
        client = LLMClient(
            base_url=creds["base_url"],
            model_id=creds["model_id"],
            api_key=creds["api_key"],
            user_email=creds.get("user_email", ""),
        )
        return await client.test_connection()

    def set_last_context(self, module: str, project_code: str = "") -> None:
        settings = self.load_settings()
        settings["last_module"] = module
        settings["last_project_code"] = project_code
        settings["updated_at"] = datetime.utcnow().isoformat()
        self._save_settings_json(settings)
        self.db.execute(
            "UPDATE settings SET last_module=?, last_project_code=?, updated_at=? WHERE id=1",
            (module, project_code, settings["updated_at"]),
        )


config_service = ConfigService()
