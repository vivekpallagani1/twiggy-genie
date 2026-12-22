"""Phase 4: Add persisted high_value_challenge fields on confirmations.

Revision ID: 0003_phase4_high_value_challenge
Revises: 0002_phase2_auth_profile
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_phase4_high_value_challenge"
down_revision = "0002_phase2_auth_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "confirmations",
        sa.Column("high_value_challenge_id", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "confirmations",
        sa.Column("high_value_challenge_issued_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("confirmations", "high_value_challenge_issued_at")
    op.drop_column("confirmations", "high_value_challenge_id")
