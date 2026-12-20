"""
Local development CLI for provisioning or promoting Prodexa administrator accounts.

Usage (from backend/ with virtual environment active):
    python -m scripts.manage_admin promote --email user@example.com
    python -m scripts.manage_admin create --email admin@example.com --name "Admin Name"
"""

import argparse
import getpass
import re
import sys

from app.core.security import hash_password
import app.db.base  # noqa: F401 - ensures all SQLAlchemy relationships are registered
from app.db.database import SessionLocal
from app.models.user import User
from app.services.audit_service import log_audit

MIN_PASSWORD_LENGTH = 12
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(raw_email: str) -> str:
    email = raw_email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise ValueError("Invalid email address format.")
    return email


def promote_user(email: str) -> int:
    try:
        email_norm = _normalize_email(email)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email_norm).first()
        if not user:
            print(f"Error: No user account found for '{email_norm}'.", file=sys.stderr)
            return 1

        previous_role = user.role
        print(f"User found: {user.email} (id={user.id}, current role='{previous_role}')")

        if previous_role == "admin":
            print("No changes made: user already has role 'admin'.")
            return 0

        confirmation = input(
            f"Type 'yes' to confirm promoting '{user.email}' from '{previous_role}' to 'admin': "
        ).strip()
        if confirmation.lower() != "yes":
            print("Aborted: explicit confirmation ('yes') was not provided.")
            return 1

        user.role = "admin"
        log_audit(
            db,
            action="ADMIN_ROLE_PROMOTED_CLI",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            actor_email=user.email,
            details=f"Promoted user {user.email} role from '{previous_role}' to 'admin' via local CLI.",
            metadata_json={
                "previous_role": previous_role,
                "new_role": "admin",
                "source": "cli",
            },
        )
        db.commit()
        print(f"Success: '{user.email}' promoted to role 'admin' (audit logged).")
        return 0
    except Exception as exc:
        db.rollback()
        print(f"Error promoting user ({type(exc).__name__}).", file=sys.stderr)
        return 1
    finally:
        db.close()


def create_admin(email: str, full_name: str) -> int:
    try:
        email_norm = _normalize_email(email)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    clean_name = full_name.strip()
    if len(clean_name) < 2 or len(clean_name) > 150:
        print("Error: --name must be between 2 and 150 characters.", file=sys.stderr)
        return 1

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email_norm).first()
        if existing:
            print(
                f"Error: Account '{email_norm}' already exists (role='{existing.role}'). "
                "Use 'promote' instead if you intend to grant admin privileges.",
                file=sys.stderr,
            )
            return 1

        password = getpass.getpass(f"Enter password for {email_norm} (min {MIN_PASSWORD_LENGTH} chars): ")
        if len(password) < MIN_PASSWORD_LENGTH:
            print(
                f"Error: Password must be at least {MIN_PASSWORD_LENGTH} characters long.",
                file=sys.stderr,
            )
            return 1

        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1

        hashed = hash_password(password)
        del password
        del confirm

        user = User(
            email=email_norm,
            full_name=clean_name,
            hashed_password=hashed,
            role="admin",
            is_active=True,
            is_demo=False,
        )
        db.add(user)
        db.flush()

        log_audit(
            db,
            action="ADMIN_PROVISIONED_CLI",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            actor_email=user.email,
            details=f"Provisioned admin account '{user.email}' via local CLI.",
            metadata_json={"role": "admin", "source": "cli"},
        )
        db.commit()
        print(f"Success: Admin account '{user.email}' created (id={user.id}, audit logged).")
        return 0
    except Exception as exc:
        db.rollback()
        print(f"Error creating admin account ({type(exc).__name__}).", file=sys.stderr)
        return 1
    finally:
        db.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.manage_admin",
        description="Secure local development CLI for Prodexa admin provisioning.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    promote_parser = subparsers.add_parser(
        "promote",
        help="Promote an existing user account to role='admin'.",
    )
    promote_parser.add_argument("--email", required=True, help="Email of the existing user.")

    create_parser = subparsers.add_parser(
        "create",
        help="Create a new account with role='admin'.",
    )
    create_parser.add_argument("--email", required=True, help="Email for the new admin account.")
    create_parser.add_argument("--name", required=True, help="Full name for the new admin account.")

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "promote":
        return promote_user(args.email)
    if args.command == "create":
        return create_admin(args.email, args.name)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
