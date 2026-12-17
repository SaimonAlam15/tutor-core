"""question_sessions: board (copy of the student's exam board) and above_level

Revision ID: 3f2a9c1d8e47
Revises: 78c9d6c7e32a
Create Date: 2026-12-17 06:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3f2a9c1d8e47"
down_revision: str | Sequence[str] | None = "78c9d6c7e32a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("question_sessions", sa.Column("board", sa.String(length=16), nullable=True))
    op.add_column(
        "question_sessions",
        sa.Column("above_level", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # existing sessions: the student's current board, and any turn the tutor marked above level
    op.execute(
        "UPDATE question_sessions qs SET board = s.board FROM students s WHERE qs.student_id = s.id"
    )
    op.execute(
        "UPDATE question_sessions qs SET above_level = true FROM session_turns t "
        "WHERE t.session_id = qs.id AND t.reply -> 'flags' ->> 'above_level' = 'true'"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("question_sessions", "above_level")
    op.drop_column("question_sessions", "board")
