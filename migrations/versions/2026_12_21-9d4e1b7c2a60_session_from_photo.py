"""question_sessions.from_photo: the question was read from a photo

Revision ID: 9d4e1b7c2a60
Revises: 3f2a9c1d8e47
Create Date: 2026-12-21 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9d4e1b7c2a60"
down_revision: str | Sequence[str] | None = "3f2a9c1d8e47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "question_sessions",
        sa.Column("from_photo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("question_sessions", "from_photo")
