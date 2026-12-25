#!/usr/bin/env python3
"""Owner/admin password reset for one OMNEXA account (no email needed).

Use when SMTP is not configured yet and the owner is locked out.
Requires direct database access (DATABASE_URL) — run it from a shell
that can reach the production database, e.g. Render Shell on the
omnexa-api service:

    python scripts/ops/reset_password.py premvishals@gmail.com

The new password is read with getpass (never argv, never logged),
hashed with Argon2 (same as the API), and all refresh-token sessions
for the user are revoked. DATABASE_URL may be postgresql:// or
postgresql+psycopg://.
"""

from __future__ import annotations

import getpass
import os
import sys
from datetime import UTC, datetime

import sqlalchemy as sa
from argon2 import PasswordHasher


def main() -> int:
    if len(sys.argv) != 2 or "@" not in sys.argv[1]:
        print(__doc__)
        return 2
    email = sys.argv[1].strip().lower()
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        print("DATABASE_URL is not set; refusing to guess a database.")
        return 2
    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://") :]

    password = getpass.getpass(f"New password for {email}: ")
    if len(password) < 8 or len(password) > 128:
        print("Password must be 8-128 characters; nothing changed.")
        return 2
    if password != getpass.getpass("Repeat new password: "):
        print("Passwords do not match; nothing changed.")
        return 2

    engine = sa.create_engine(database_url)
    now = datetime.now(UTC)
    with engine.begin() as conn:
        user_id = conn.execute(
            sa.text("SELECT id FROM users WHERE email = :email"), {"email": email}
        ).scalar()
        if user_id is None:
            print(f"No user with email {email}; nothing changed.")
            return 1
        conn.execute(
            sa.text("UPDATE users SET password_hash = :hash, updated_at = :now WHERE id = :id"),
            {"hash": PasswordHasher().hash(password), "now": now, "id": user_id},
        )
        revoked = conn.execute(
            sa.text(
                "UPDATE refresh_tokens SET is_revoked = true, revoked_at = :now "
                "WHERE user_id = :id AND is_revoked = false"
            ),
            {"now": now, "id": user_id},
        ).rowcount
        # Invalidate any outstanding emailed reset tokens too.
        conn.execute(
            sa.text(
                "UPDATE password_reset_tokens SET used_at = :now "
                "WHERE user_id = :id AND used_at IS NULL"
            ),
            {"now": now, "id": user_id},
        )
    print(f"Password updated for {email}; {revoked} session(s) revoked. Sign in again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
