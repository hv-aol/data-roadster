from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

KEYCHAIN_SERVICE = "date-roadster-master-key"
KEYCHAIN_ACCOUNT = "roadster"
DEFAULT_KEY_FILE = Path.home() / ".config" / "date-roadster" / "master.key"


def generate_master_key() -> str:
    return Fernet.generate_key().decode("ascii")


def _read_key_from_keychain() -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        res = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                KEYCHAIN_ACCOUNT,
                "-w",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError:
        return None
    return None


def store_key_in_keychain(key: str) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("macOS Keychain is only available on Darwin.")
    subprocess.run(
        [
            "security",
            "add-generic-password",
            "-U",
            "-s",
            KEYCHAIN_SERVICE,
            "-a",
            KEYCHAIN_ACCOUNT,
            "-w",
            key,
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def get_key_file_path() -> Path:
    raw = os.environ.get("ROADSTER_KEY_FILE", "").strip()
    return Path(raw).expanduser() if raw else DEFAULT_KEY_FILE


def store_key_in_file(key: str) -> Path:
    path = get_key_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(key + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def get_master_key() -> str:
    env_key = os.environ.get("ROADSTER_MASTER_KEY", "").strip()
    if env_key:
        return env_key

    kc_key = _read_key_from_keychain()
    if kc_key:
        return kc_key

    key_file = get_key_file_path()
    if key_file.exists():
        content = key_file.read_text(encoding="utf-8").strip()
        if content:
            return content

    raise RuntimeError(
        "No master key found. Run `python scripts/manage_secrets.py init-key` "
        "or set ROADSTER_MASTER_KEY."
    )


def encrypt_secret(plaintext: str, master_key: str | None = None) -> str:
    key = (master_key or get_master_key()).encode("ascii")
    token = Fernet(key).encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"fernet:{token}"


def decrypt_secret(ciphertext: str, master_key: str | None = None) -> str:
    raw = ciphertext.strip()
    if raw.startswith("fernet:"):
        raw = raw[len("fernet:") :]
    key = (master_key or get_master_key()).encode("ascii")
    try:
        return Fernet(key).decrypt(raw.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt secret: invalid master key or corrupted token.") from exc


def resolve_db_password() -> str:
    enc = os.environ.get("PGPASSWORD_ENC", "").strip()
    if enc:
        return decrypt_secret(enc)
    return os.environ.get("PGPASSWORD", "")


def resolve_staging_db_password() -> str:
    enc = os.environ.get("STAGING_DB_USER_PWD", "").strip()
    if enc:
        return decrypt_secret(enc) if enc.startswith("fernet:") or len(enc) > 40 else enc
    return ""
