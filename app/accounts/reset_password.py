"""Set a new password for any account, e.g. a student who has no email to get a reset link.
The old one can't be recovered, only its hash is stored. Run this on the server:

    uv run python -m app.accounts.reset_password rafi_7

The login is an email or a username. It asks for the new password twice (min 8 characters) and
signs the account out on every device. DATABASE_URL comes from .env as usual."""

from __future__ import annotations

import argparse
import getpass
import sys

from ..core.config import get_settings
from ..core.db import get_sessionmaker
from .create_admin import MIN_PASSWORD
from .repository import RefreshTokenRepository, UserRepository
from .service import AuthService


class UnknownLogin(Exception):
    def __init__(self, login: str) -> None:
        super().__init__(f"no account with login {login}")


def reset_password(login: str, password: str) -> None:
    """Raises UnknownLogin if nobody has that login, ValueError for a short password."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
    login = login.strip().lower()
    with get_sessionmaker()() as db:
        users = UserRepository(db)
        user = users.get_by_login(login)
        if user is None:
            raise UnknownLogin(login)
        AuthService(db, users, RefreshTokenRepository(db), get_settings()).set_password(
            user, password
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("login", help="email or username")
    args = parser.parse_args(argv)
    password = getpass.getpass("New password: ")
    if password != getpass.getpass("Again: "):
        print("passwords don't match", file=sys.stderr)
        return 2
    try:
        reset_password(args.login, password)
    except (UnknownLogin, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"password changed for {args.login.strip().lower()}; signed out everywhere")
    return 0


if __name__ == "__main__":
    sys.exit(main())
