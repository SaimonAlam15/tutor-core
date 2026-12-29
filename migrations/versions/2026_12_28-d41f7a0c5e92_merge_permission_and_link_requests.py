"""merge permission links and link requests

Both followed ef29441d7c11, on two branches. This joins them without changing either, so a
database that already ran one of them still gets the other.

Revision ID: d41f7a0c5e92
Revises: b263e9e8a78c, 8cce5321dbeb
Create Date: 2026-12-28 17:30:00.000000

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "d41f7a0c5e92"
down_revision: str | Sequence[str] | None = ("b263e9e8a78c", "8cce5321dbeb")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""


def downgrade() -> None:
    """Downgrade schema."""
