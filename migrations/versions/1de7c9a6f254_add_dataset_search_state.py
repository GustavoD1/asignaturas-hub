"""Track the freshness of the public dataset index."""

import sqlalchemy as sa
from alembic import op

revision = "1de7c9a6f254"
down_revision = "f3a1c2d4e5b6"
branch_labels = None
depends_on = None


def upgrade():
    table = op.create_table(
        "dataset_search_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("pending", sa.BigInteger(), nullable=False),
        sa.Column("rebuilt_through", sa.BigInteger()),
    )
    op.bulk_insert(table, [{"id": 1, "generation": 0, "pending": 0, "rebuilt_through": None}])


def downgrade():
    op.drop_table("dataset_search_state")
