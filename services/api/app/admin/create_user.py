"""Create (or reset) an admin user and print the TOTP enrolment URI.

python -m app.admin.create_user --email ops@example.com --role editor
"""

from __future__ import annotations

import argparse
import asyncio
import getpass

from sqlalchemy import func, select

from app.admin import totp
from app.admin.passwords import hash_password
from app.db.models import AdminUser, AuditLog
from app.db.session import get_sessionmaker


async def create(email: str, role: str, password: str) -> str:
    secret = totp.new_secret()
    async with get_sessionmaker()() as session, session.begin():
        user = await session.scalar(
            select(AdminUser).where(func.lower(AdminUser.email) == email.lower())
        )
        if user is None:
            user = AdminUser(email=email, role=role)
            session.add(user)
        user.role = role
        user.password_hash = hash_password(password)
        user.totp_secret = secret
        user.active = True
        await session.flush()
        session.add(
            AuditLog(
                actor="cli",
                action="admin.user_upsert",
                entity="admin_user",
                entity_id=user.id,
                diff={"email": email, "role": role},
            )
        )
    return totp.provisioning_uri(secret, email)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--role", choices=["admin", "editor"], default="editor")
    ap.add_argument("--password", help="omit to be prompted")
    a = ap.parse_args()
    password = a.password or getpass.getpass("Password: ")
    if len(password) < 12:
        raise SystemExit("password must be at least 12 characters")
    uri = asyncio.run(create(a.email, a.role, password))
    print("Add this to your authenticator app (shown once):")
    print(uri)


if __name__ == "__main__":
    main()
