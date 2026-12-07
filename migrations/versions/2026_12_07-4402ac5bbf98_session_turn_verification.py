"""session turn verification: session_turns.verification for solution checks

Revision ID: 4402ac5bbf98
Revises: 8d305755de85
Create Date: 2026-12-07 19:08:17.220920

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4402ac5bbf98'
down_revision: Union[str, Sequence[str], None] = '8d305755de85'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('session_turns', sa.Column('verification', sa.String(length=16), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('session_turns', 'verification')
