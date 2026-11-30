from pathlib import Path

from alembic import op

revision = "0001_identity"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    source = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    if op.get_context().as_sql:
        op.execute(source)
    else:
        op.get_bind().exec_driver_sql(source)


def downgrade():
    op.execute("DROP SCHEMA auth CASCADE")
    op.execute("DROP SCHEMA identity CASCADE")
