"""merge asignatura and api_key migrations

Revision ID: 33b45e340d15
Revises: 8e8c5336028c, d9e10cbd864c
Create Date: 2026-12-07 17:45:26.496877

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '33b45e340d15'
down_revision = ('8e8c5336028c', 'd9e10cbd864c')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
