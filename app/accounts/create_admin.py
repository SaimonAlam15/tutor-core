"""Create a staff admin account. Admins can't sign up through the API; run this on the server:

    uv run python -m app.accounts.create_admin admin@example.com

It asks for the password twice (min 8 characters). DATABASE_URL comes from .env as usual."""

from __future__ import annotations

import argparse
import getpass
import sys

from ..core.config import get_settings
from ..core.db import get_sessionmaker
from .models import Role
from .repository import RefreshTokenRepository, UserRepository
from .service import AuthService, LoginTaken

MIN_PASSWORD = 8


def create_admin(email: str, password: str) -> None:
    """Raises LoginTaken if the email is already registered, ValueError for a short password."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
    with get_sessionmaker()() as db:
        auth = AuthService(db, UserRepository(db), RefreshTokenRepository(db), get_settings())
        auth.create_user(email=email, username=None, password=password, role=Role.ADMIN)
        db.commit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email")
    args = parser.parse_args(argv)
    if "@" not in args.email:
        print("that doesn't look like an email address", file=sys.stderr)
        return 2
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Again: "):
        print("passwords don't match", file=sys.stderr)
        return 2
    try:
        create_admin(args.email, password)
    except (LoginTaken, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"admin {args.email.strip().lower()} created")
    return 0


if __name__ == "__main__":
    sys.exit(main())
