from pathlib import Path

from alembic import op

revision = "0004_files"
down_revision = "0003_reports"
branch_labels = None
depends_on = None


def upgrade():
    source = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    if op.get_context().as_sql:
        op.execute(source)
    else:
        op.get_bind().exec_driver_sql(source)


def downgrade():
    previous = Path(__file__).with_name("0003_reports.sql").read_text(encoding="utf-8")
    source = previous.split("CREATE FUNCTION reports.can_link_attachment", 1)[1].split("$$;", 1)[0]
    op.execute("CREATE OR REPLACE FUNCTION reports.can_link_attachment" + source + "$$;")
    op.execute("DROP POLICY attachment_insert ON reports.attachments")
    op.execute("REVOKE INSERT ON reports.attachments FROM investigation_runtime")
    op.execute("DROP FUNCTION reports.stage_file(uuid), reports.queue_file(uuid), reports.claim_file(), "
               "reports.finish_file(uuid, integer, text, boolean), reports.discard_file(uuid), "
               "reports.change_download(uuid, uuid, boolean), reports.can_download(uuid), reports.download_candidates(uuid)")
    op.execute("DROP TABLE reports.file_jobs, reports.drafts, reports.download_grants")
    op.execute("ALTER TABLE reports.attachments DROP COLUMN envelope, DROP COLUMN page_count, "
               "DROP COLUMN failure, DROP COLUMN discarded")
