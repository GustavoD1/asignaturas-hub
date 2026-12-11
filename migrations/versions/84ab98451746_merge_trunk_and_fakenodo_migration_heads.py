"""merge trunk and fakenodo migration heads

Revision ID: 84ab98451746
Revises: 1de7c9a6f254, f22dee4b57cb
Create Date: 2026-12-11 10:40:56.532153

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '84ab98451746'
down_revision = ('1de7c9a6f254', 'f22dee4b57cb')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
