from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

from app.secrets import (  # noqa: E402
    decrypt_secret,
    encrypt_secret,
    generate_master_key,
    get_master_key,
    store_key_in_file,
    store_key_in_keychain,
)


def _upsert_env_var(env_path: Path, key: str, value: str, *, remove_keys: tuple[str, ...] = ()) -> None:
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    filtered: list[str] = []
    replaced = False
    for line in lines:
        stripped = line.strip()
        if any(stripped.startswith(f"{rk}=") for rk in remove_keys):
            continue
        if stripped.startswith(f"{key}="):
            filtered.append(f"{key}={value}")
            replaced = True
        else:
            filtered.append(line)

    if not replaced:
        filtered.append(f"{key}={value}")

    env_path.write_text("\n".join(filtered) + "\n", encoding="utf-8")
    env_path.chmod(0o600)


def cmd_init_key(store: str) -> None:
    key = generate_master_key()
    if store == "keychain":
        store_key_in_keychain(key)
        print("Master key generated and stored in macOS Keychain (service: date-roadster-master-key).")
    elif store == "file":
        path = store_key_in_file(key)
        print(f"Master key generated and stored at {path} (permissions 0600).")
    else:
        print(f"ROADSTER_MASTER_KEY={key}")


def cmd_encrypt_db(env_file: Path) -> None:
    try:
        master_key = get_master_key()
    except RuntimeError:
        default_store = "keychain" if sys.platform == "darwin" else "file"
        print(f"No master key found. Initializing new master key in {default_store}...")
        cmd_init_key(default_store)
        master_key = get_master_key()

    pw1 = getpass.getpass("Enter PostgreSQL password (hidden): ")
    if not pw1:
        print("Aborted: empty password.", file=sys.stderr)
        sys.exit(1)
    pw2 = getpass.getpass("Confirm PostgreSQL password: ")
    if pw1 != pw2:
        print("Aborted: passwords do not match.", file=sys.stderr)
        sys.exit(1)

    token = encrypt_secret(pw1, master_key=master_key)
    _upsert_env_var(env_file, "PGPASSWORD_ENC", token, remove_keys=("PGPASSWORD",))
    print(f"Encrypted password written to {env_file} as PGPASSWORD_ENC (plaintext PGPASSWORD removed).")


def cmd_encrypt_staging(env_file: Path) -> None:
    try:
        master_key = get_master_key()
    except RuntimeError:
        default_store = "keychain" if sys.platform == "darwin" else "file"
        print(f"No master key found. Initializing new master key in {default_store}...")
        cmd_init_key(default_store)
        master_key = get_master_key()

    pw1 = getpass.getpass("Enter Staging MySQL password (hidden): ")
    if not pw1:
        print("Aborted: empty password.", file=sys.stderr)
        sys.exit(1)
    pw2 = getpass.getpass("Confirm Staging MySQL password: ")
    if pw1 != pw2:
        print("Aborted: passwords do not match.", file=sys.stderr)
        sys.exit(1)

    token = encrypt_secret(pw1, master_key=master_key)
    _upsert_env_var(env_file, "STAGING_DB_USER_PWD", token)
    print(f"Encrypted staging password written to {env_file} as STAGING_DB_USER_PWD.")


def cmd_verify(env_file: Path) -> None:
    load_dotenv(env_file, override=True)
    import os

    enc = os.environ.get("PGPASSWORD_ENC", "").strip()
    if not enc:
        print(f"No PGPASSWORD_ENC found in {env_file}.", file=sys.stderr)
        sys.exit(1)
    plaintext = decrypt_secret(enc)
    print(f"OK: PGPASSWORD_ENC in {env_file} decrypted successfully (length {len(plaintext)} chars).")

def cmd_staging_verify(env_file: Path) -> None:
    load_dotenv(env_file, override=True)
    import os

    enc = os.environ.get("STAGING_DB_USER_PWD", "").strip()
    if not enc:
        print(f"No STAGING_DB_USER_PWD found in {env_file}.", file=sys.stderr)
        sys.exit(1)
    plaintext = decrypt_secret(enc)
    print(f"OK: STAGING_DB_USER_PWD in {env_file} decrypted successfully (length {len(plaintext)} chars).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage encrypted DB credentials for Date Roadster.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-key", help="Generate a Fernet master key.")
    p_init.add_argument(
        "--store",
        choices=["keychain", "file", "print"],
        default="keychain" if sys.platform == "darwin" else "file",
        help="Where to store the generated master key.",
    )

    p_enc = sub.add_parser("encrypt-db", help="Interactively encrypt PostgreSQL password into .env.")
    p_enc.add_argument(
        "--env-file",
        type=Path,
        default=BACKEND_DIR / ".env",
        help="Target .env file (default: backend/.env).",
    )

    p_stg = sub.add_parser("encrypt-staging", help="Interactively encrypt Staging MySQL password into .env.")
    p_stg.add_argument(
        "--env-file",
        type=Path,
        default=BACKEND_DIR / ".env",
        help="Target .env file (default: backend/.env).",
    )

    p_ver = sub.add_parser("verify", help="Verify that PGPASSWORD_ENC in .env decrypts cleanly.")
    p_ver.add_argument(
        "--env-file",
        type=Path,
        default=BACKEND_DIR / ".env",
        help="Target .env file (default: backend/.env).",
    )

    p_ver = sub.add_parser("staging-verify", help="Verify that STAGING_DB_USER_PWD in .env decrypts cleanly.")
    p_ver.add_argument(
        "--env-file",
        type=Path,
        default=BACKEND_DIR / ".env",
        help="Target .env file (default: backend/.env).",
    )

    args = parser.parse_args()
    if args.command == "init-key":
        cmd_init_key(args.store)
    elif args.command == "encrypt-db":
        cmd_encrypt_db(args.env_file)
    elif args.command == "encrypt-staging":
        cmd_encrypt_staging(args.env_file)
    elif args.command == "verify":
        cmd_verify(args.env_file)
    elif args.command == "staging-verify":
        cmd_staging_verify(args.env_file)


if __name__ == "__main__":
    main()
