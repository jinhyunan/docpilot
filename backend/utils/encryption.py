import json
from pathlib import Path

from cryptography.fernet import Fernet


class EncryptionService:
    def __init__(self, key_path: Path, secrets_path: Path):
        self.key_path = key_path
        self.secrets_path = secrets_path
        self._ensure_key()

    def _ensure_key(self) -> None:
        if not self.key_path.exists():
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            key = Fernet.generate_key()
            self.key_path.write_bytes(key)

    def _fernet(self) -> Fernet:
        key = self.key_path.read_bytes()
        return Fernet(key)

    def save_secrets(self, api_key: str) -> None:
        data = {"api_key": api_key}
        encrypted = self._fernet().encrypt(json.dumps(data).encode("utf-8"))
        self.secrets_path.parent.mkdir(parents=True, exist_ok=True)
        self.secrets_path.write_bytes(encrypted)

    def load_secrets(self) -> dict[str, str]:
        if not self.secrets_path.exists():
            return {"api_key": ""}
        encrypted = self.secrets_path.read_bytes()
        decrypted = self._fernet().decrypt(encrypted).decode("utf-8")
        data = json.loads(decrypted)
        return {"api_key": data.get("api_key", "")}

