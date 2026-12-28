"""Delete accounts for good once their waiting period (DELETION_GRACE_DAYS) is over. Nothing else
does this, so run it every day on the server:

    uv run python -m app.privacy.purge            # add --dry-run to only count them

Deleting the user row removes everything that belongs to it: profile, sign-ins, links, invites,
consents, sessions, turns and safety flags. Token counts in llm_calls stay, with no link to the
student and no text.

This includes safety flags that nobody has reviewed: a student's data doesn't outlive the waiting
period for any reason (Saimon, 2026-12-28). Until then the review queue shows those flags first,
with the date they'll be erased, so check it every day."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import models  # noqa: F401  (register every table before the first query)
from ..accounts.models import User
from ..core.config import get_settings
from ..core.db import get_sessionmaker
from ..sessions.models import SafetyFlag
from ..students.models import Student


@dataclass
class PurgeResult:
    deleted: int
    unreviewed: int  # safety flags erased with them that nobody had reviewed


def purge(db: Session, grace_days: int, *, dry_run: bool = False) -> PurgeResult:
    """Commits, unless it's a dry run."""
    due = User.deletion_requested_at <= datetime.now(UTC) - timedelta(days=grace_days)
    # locked, so a deletion that's cancelled meanwhile is either seen here or waits for us
    ids = db.scalars(select(User.id).where(due).with_for_update()).all()
    unreviewed = db.scalar(
        select(func.count())
        .select_from(SafetyFlag)
        .join(Student, Student.id == SafetyFlag.student_id)
        .where(Student.user_id.in_(ids), SafetyFlag.reviewed_at.is_(None))
    )
    if dry_run:
        db.rollback()
    else:
        db.execute(
            delete(User).where(User.id.in_(ids)).execution_options(synchronize_session=False)
        )
        db.commit()
    return PurgeResult(deleted=len(ids), unreviewed=unreviewed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="count them, delete nothing")
    args = parser.parse_args(argv)
    with get_sessionmaker()() as db:
        result = purge(db, get_settings().deletion_grace_days, dry_run=args.dry_run)
    print(f"{result.deleted} account(s) {'would be ' if args.dry_run else ''}deleted")
    if result.unreviewed:
        print(f"including {result.unreviewed} safety flag(s) that nobody had reviewed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
