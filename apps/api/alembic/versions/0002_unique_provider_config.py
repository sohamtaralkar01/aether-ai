"""Enforce unique (user_id, provider) on provider_configs.

Safely deduplicates any pre-existing duplicate rows by keeping the newest row
per (user_id, provider) before creating the unique index.

Revision ID: 0002_unique_provider_config
Revises: 0001_initial_schema
Create Date: 2026-12-28
"""

from typing import Sequence, Union
from alembic import op
from sqlalchemy import inspect, text

revision: str = "0002_unique_provider_config"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "ix_provider_configs_user_provider"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "provider_configs" not in inspector.get_table_names():
        return

    # Keep only the newest row per (user_id, provider) if duplicates existed prior to this constraint.
    bind.execute(
        text(
            """
            DELETE FROM provider_configs
            WHERE id IN (
                SELECT p1.id
                FROM provider_configs p1
                JOIN provider_configs p2
                  ON p1.user_id = p2.user_id
                 AND p1.provider = p2.provider
                 AND (
                     p1.created_at < p2.created_at
                     OR (p1.created_at = p2.created_at AND p1.id < p2.id)
                 )
            )
            """
        )
    )

    existing = {idx["name"]: idx for idx in inspector.get_indexes("provider_configs")}
    if INDEX_NAME in existing and existing[INDEX_NAME].get("unique"):
        return
    if INDEX_NAME in existing:
        op.drop_index(INDEX_NAME, table_name="provider_configs")
    op.create_index(INDEX_NAME, "provider_configs", ["user_id", "provider"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "provider_configs" not in inspector.get_table_names():
        return
    existing = {idx["name"]: idx for idx in inspector.get_indexes("provider_configs")}
    if INDEX_NAME in existing:
        op.drop_index(INDEX_NAME, table_name="provider_configs")
    op.create_index(INDEX_NAME, "provider_configs", ["user_id", "provider"], unique=False)
