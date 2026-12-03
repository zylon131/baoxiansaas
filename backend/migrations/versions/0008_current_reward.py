from alembic import op

revision = "0008_current_reward"
down_revision = "0007_audit_source"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        -- 当前执行人本次派单的报酬：最近一次派单记录的报酬，如有特殊调整则取最新一次调整值。
        CREATE FUNCTION billing.current_reward(task uuid)
        RETURNS TABLE (task_type text, assignee_id uuid, base_cents bigint, cents bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT t.task_type, a.investigator_id, a.reward_cents, coalesce((
                SELECT r.cents FROM billing.reward_adjustments r
                WHERE r.task_id = t.id AND r.assignment = a.ordinal ORDER BY r.id DESC LIMIT 1
            ), a.reward_cents)
            FROM work.tasks t JOIN LATERAL (
                SELECT s.ordinal, s.investigator_id, s.reward_cents FROM work.task_assignments s
                WHERE s.task_id = t.id ORDER BY s.ordinal DESC LIMIT 1
            ) a ON true
            WHERE t.id = task AND t.assignee_id IS NOT NULL AND identity.has_role('platform_admin');
        $$;
        REVOKE ALL ON FUNCTION billing.current_reward(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION billing.current_reward(uuid) TO investigation_runtime;
    """)


def downgrade():
    op.execute("DROP FUNCTION billing.current_reward(uuid);")
