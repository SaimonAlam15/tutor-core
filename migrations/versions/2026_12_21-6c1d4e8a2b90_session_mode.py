"""question_sessions: mode (solve|learn) and from_session_id

Revision ID: 6c1d4e8a2b90
Revises: 3f2a9c1d8e47
Create Date: 2026-12-21 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6c1d4e8a2b90"
down_revision: str | Sequence[str] | None = "3f2a9c1d8e47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # every existing session is a Solve session: Learn mode didn't exist
    op.add_column(
        "question_sessions",
        sa.Column(
            "mode",
            sa.Enum(
                "solve",
                "learn",
                name="sessionmode",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="solve",
            nullable=False,
        ),
    )
    op.add_column("question_sessions", sa.Column("from_session_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "question_sessions_from_session_id_fkey",
        "question_sessions",
        "question_sessions",
        ["from_session_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "question_sessions_from_session_id_fkey", "question_sessions", type_="foreignkey"
    )
    op.drop_column("question_sessions", "from_session_id")
    op.drop_column("question_sessions", "mode")  # drops its CHECK too
