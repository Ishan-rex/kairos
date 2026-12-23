"""Add optional image attachment metadata columns to messages

Revision ID: 0002_message_attachments
Revises: 0001_initial_schema
Create Date: 2026-12-22 14:55:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_message_attachments"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("attachment_name", sa.String(length=200), nullable=True))
    op.add_column("messages", sa.Column("attachment_mime", sa.String(length=60), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "attachment_mime")
    op.drop_column("messages", "attachment_name")
