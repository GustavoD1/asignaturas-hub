"""Link subjects to their JSON files

Revision ID: 8e8c5336028c
Revises: 9b982c38c21b
Create Date: 2026-12-05 16:13:32.098124

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '8e8c5336028c'
down_revision = '9b982c38c21b'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    existing_row = connection.execute(sa.text("SELECT id FROM asignatura LIMIT 1")).first()
    if existing_row is not None:
        raise RuntimeError(
            "Hay asignaturas existentes. Vincula sus JSON antes de aplicar esta migración."
        )

    op.add_column("asignatura",sa.Column("asignatura_file_id", sa.Integer(), nullable=False),)
    op.create_foreign_key(
        "fk_asignatura_asignatura_file_id",
        "asignatura",
        "asignatura_file",
        ["asignatura_file_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_asignatura_asignatura_file_id",
        "asignatura",
        ["asignatura_file_id"],
    )


def downgrade():
    op.drop_constraint("fk_asignatura_asignatura_file_id", "asignatura", type_="foreignkey")
    op.drop_constraint("uq_asignatura_asignatura_file_id", "asignatura", type_="unique")
    op.drop_column("asignatura", "asignatura_file_id")
