"""store zenodo api url on dataset metadata

Revision ID: f22dee4b57cb
Revises: f3a1c2d4e5b6
Create Date: 2026-12-11 08:17:20.015728

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f22dee4b57cb'
down_revision = 'f3a1c2d4e5b6'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "ds_meta_data",
        sa.Column("zenodo_api_url", sa.String(length=512), nullable=True),
    )


def downgrade():
    op.drop_column("ds_meta_data", "zenodo_api_url")
