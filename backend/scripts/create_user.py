from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.auth import VALID_ROLES, register_user, update_user_role  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or update a Data Pulse portal user in SQLite (bcrypt).")
    parser.add_argument("username", help="Login username")
    parser.add_argument("--desks", help="Comma-separated desk IDs (e.g. '1' or '1,22')")
    parser.add_argument("--role", choices=VALID_ROLES, default="user", help="User role (admin, power_user, user)")
    parser.add_argument("--set-role", action="store_true", help="Update role of an existing user without recreating")
    args = parser.parse_args()

    if args.set_role:
        updated = update_user_role(args.username, args.role)
        if not updated:
            print(f"User '{args.username}' not found.", file=sys.stderr)
            sys.exit(1)
        print(f"Updated '{args.username}' role to '{args.role}'.")
        return

    if not args.desks:
        parser.error("--desks is required when creating a new user.")

    pw1 = getpass.getpass(f"Password for '{args.username}': ")
    pw2 = getpass.getpass("Confirm password: ")
    if not pw1 or pw1 != pw2:
        print("Aborted: empty or mismatched passwords.", file=sys.stderr)
        sys.exit(1)

    created = register_user(args.username, pw1, args.desks, role=args.role)
    if not created:
        print(f"User '{args.username}' already exists.", file=sys.stderr)
        sys.exit(1)
    print(f"Created user '{args.username}' (role={args.role}) with desk_ids={args.desks}.")


if __name__ == "__main__":
    main()
