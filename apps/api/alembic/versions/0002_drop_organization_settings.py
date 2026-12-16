# docextract-ai/apps/api/alembic/versions/0002_drop_organization_settings.py

"""drop organization_settings table

The Settings feature was removed in Phase 12.6. With no readers and no
writers, the table is dead weight. Dropping it as a separate migration
(not an edit of 0001) preserves the audit trail of schema history and
keeps rollback trivial (re-run the migration's downgrade).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.drop_index("ix_organization_settings_updated_by", table_name="organization_settings")
    op.drop_table("organization_settings")


def downgrade() -> None:
    import sqlalchemy as sa
    from sqlalchemy.dialects import postgresql

    op.create_table(
        "organization_settings",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_organization_settings_organization_id_organizations"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_organization_settings_updated_by_users"),
        ),
        sa.PrimaryKeyConstraint("organization_id", "key", name=op.f("pk_organization_settings")),
    )
    op.create_index(
        "ix_organization_settings_updated_by",
        "organization_settings",
        ["updated_by"],
        unique=False,
    )
