"""hint leak guard: hidden answer key on question_sessions, guard status on session_turns

Revision ID: bceb1b9bb459
Revises: 4402ac5bbf98
Create Date: 2026-12-07 20:56:47.532418

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "bceb1b9bb459"
down_revision: str | Sequence[str] | None = "4402ac5bbf98"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("question_sessions", sa.Column("answer_key", sa.Text(), nullable=True))
    op.add_column(
        "question_sessions", sa.Column("answer_kind", sa.String(length=16), nullable=True)
    )
    op.add_column(
        "question_sessions", sa.Column("answer_key_status", sa.String(length=16), nullable=True)
    )
    op.add_column("session_turns", sa.Column("guard", sa.String(length=16), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("session_turns", "guard")
    op.drop_column("question_sessions", "answer_key_status")
    op.drop_column("question_sessions", "answer_kind")
    op.drop_column("question_sessions", "answer_key")
