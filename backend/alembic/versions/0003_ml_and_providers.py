"""Add local ML telemetry on messages and provider column on agent_runs

Revision ID: 0003_ml_and_providers
Revises: 0002_message_attachments
Create Date: 2026-12-22 15:10:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_ml_and_providers"
down_revision: str | None = "0002_message_attachments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("predicted_intent", sa.String(length=32), nullable=True))
    op.add_column("messages", sa.Column("intent_confidence", sa.Float(), nullable=True))
    op.add_column("messages", sa.Column("injection_score", sa.Float(), nullable=True))
    op.add_column(
        "messages",
        sa.Column("injection_flagged", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "agent_runs",
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="gemini"),
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "provider")
    op.drop_column("messages", "injection_flagged")
    op.drop_column("messages", "injection_score")
    op.drop_column("messages", "intent_confidence")
    op.drop_column("messages", "predicted_intent")
