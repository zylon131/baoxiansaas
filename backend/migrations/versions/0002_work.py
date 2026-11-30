from pathlib import Path

from alembic import op

revision = "0002_work"
down_revision = "0001_identity"
branch_labels = None
depends_on = None


def upgrade():
    source = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    if op.get_context().as_sql:
        op.execute(source)
    else:
        op.get_bind().exec_driver_sql(source)


def downgrade():
    op.execute("DROP SCHEMA work CASCADE")
