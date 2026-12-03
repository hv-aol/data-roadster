from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.auth import register_user  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a Date Roadster portal user in SQLite (bcrypt).")
    parser.add_argument("username", help="Login username")
    parser.add_argument("--desks", required=True, help="Comma-separated desk IDs (e.g. '1' or '1,22')")
    args = parser.parse_args()

    pw1 = getpass.getpass(f"Password for '{args.username}': ")
    pw2 = getpass.getpass("Confirm password: ")
    if not pw1 or pw1 != pw2:
        print("Aborted: empty or mismatched passwords.", file=sys.stderr)
        sys.exit(1)

    created = register_user(args.username, pw1, args.desks)
    if not created:
        print(f"User '{args.username}' already exists.", file=sys.stderr)
        sys.exit(1)
    print(f"Created user '{args.username}' with desk_ids={args.desks}.")


if __name__ == "__main__":
    main()
