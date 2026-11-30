from pathlib import Path

from alembic import op

revision = "0003_reports"
down_revision = "0002_work"
branch_labels = None
depends_on = None


def upgrade():
    source = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    if op.get_context().as_sql:
        op.execute(source)
    else:
        op.get_bind().exec_driver_sql(source)


def downgrade():
    op.execute("DROP POLICY task_investigator_submit ON work.tasks")
    op.execute("DROP POLICY history_investigator_append ON work.task_history")
    op.execute("DROP POLICY assignment_billing_snapshot ON work.task_assignments")
    op.execute("DROP SCHEMA billing CASCADE")
    op.execute("DROP SCHEMA reports CASCADE")
    op.execute("ALTER TABLE work.tasks DROP CONSTRAINT work_tasks_id_insurer")
