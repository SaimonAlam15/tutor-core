"""safety flag review: admin role, review outcome and reviewer

Revision ID: 5b1e0c7d9a21
Revises: eefcdbb330a9
Create Date: 2026-12-15 11:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5b1e0c7d9a21"
down_revision: str | Sequence[str] | None = "eefcdbb330a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OUTCOMES = ("false_alarm", "monitor", "contact_parent", "escalate")


def upgrade() -> None:
    """Upgrade schema."""
    # users.role gains "admin" (link_invites.invitee_role stays student|parent)
    op.drop_constraint("role", "users", type_="check")
    op.create_check_constraint("role", "users", "role IN ('student', 'parent', 'admin')")

    op.add_column(
        "safety_flags",
        sa.Column(
            "outcome",
            sa.Enum(
                *OUTCOMES,
                name="reviewoutcome",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=True,
        ),
    )
    op.add_column("safety_flags", sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "safety_flags_reviewed_by_user_id_fkey",
        "safety_flags",
        "users",
        ["reviewed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # any flag reviewed before this migration has no outcome; there shouldn't be any
    op.execute("UPDATE safety_flags SET reviewed_at = NULL WHERE outcome IS NULL")
    op.create_check_constraint(
        "flag_review_complete", "safety_flags", "(reviewed_at IS NULL) = (outcome IS NULL)"
    )
    # the review queue: unreviewed flags, oldest first
    op.create_index(
        "ix_safety_flags_unreviewed",
        "safety_flags",
        ["created_at"],
        postgresql_where=sa.text("reviewed_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_safety_flags_unreviewed", table_name="safety_flags")
    op.drop_constraint("flag_review_complete", "safety_flags", type_="check")
    op.drop_constraint("safety_flags_reviewed_by_user_id_fkey", "safety_flags", type_="foreignkey")
    op.drop_column("safety_flags", "reviewed_by_user_id")
    op.drop_column("safety_flags", "outcome")  # drops its CHECK too
    op.execute("DELETE FROM users WHERE role = 'admin'")
    op.drop_constraint("role", "users", type_="check")
    op.create_check_constraint("role", "users", "role IN ('student', 'parent')")
