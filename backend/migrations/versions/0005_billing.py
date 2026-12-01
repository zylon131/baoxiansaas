from alembic import op

revision = "0005_billing"
down_revision = "0004_files"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE POLICY fee_read ON billing.normal_fees FOR SELECT USING (
            identity.has_role('platform_admin')
            OR (identity.has_role('finance') AND EXISTS (
                SELECT 1 FROM identity.organizations o
                WHERE o.id = identity.organization_id() AND o.kind = 'platform'
            ))
            OR ((identity.has_role('insurer_staff') OR identity.has_role('finance')) AND identity.local_org(insurer_id))
            OR ((identity.has_role('supervisor') OR identity.has_role('finance')) AND identity.local_org(investigator_org_id))
            OR (identity.has_role('investigator') AND identity.actor_id() = investigator_id
                AND identity.local_org(investigator_org_id))
        );
        GRANT SELECT ON billing.normal_fees TO investigation_runtime;
        CREATE INDEX fee_completed ON billing.normal_fees (completed_at, task_id);
        CREATE INDEX fee_insurer_completed ON billing.normal_fees (insurer_id, completed_at, task_id);
        CREATE INDEX fee_company_completed ON billing.normal_fees (investigator_org_id, completed_at, task_id);
        CREATE INDEX fee_worker_completed ON billing.normal_fees (investigator_id, completed_at, task_id);

        CREATE POLICY organization_price_manage ON work.organization_prices USING (identity.has_role('platform_admin'));
        CREATE POLICY investigator_rate_manage ON work.investigator_rates USING (identity.has_role('platform_admin'));
        GRANT SELECT, INSERT, UPDATE (cents) ON work.organization_prices, work.investigator_rates
            TO investigation_runtime;

        CREATE TABLE billing.reward_adjustments (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            task_id uuid NOT NULL,
            assignment integer NOT NULL,
            actor_id uuid NOT NULL REFERENCES identity.users (id),
            cents bigint NOT NULL CHECK (cents >= 0),
            reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 500),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (task_id, assignment) REFERENCES work.task_assignments (task_id, ordinal)
        );
        ALTER TABLE billing.reward_adjustments ENABLE ROW LEVEL SECURITY;
        CREATE INDEX reward_latest ON billing.reward_adjustments (task_id, assignment, id DESC);

        CREATE FUNCTION billing.adjust_reward(task uuid, amount bigint, explanation text)
        RETURNS TABLE (assignment integer, previous_cents bigint, cents bigint)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE current_task record;
        DECLARE current_assignment record;
        DECLARE previous bigint;
        BEGIN
            IF NOT identity.has_role('platform_admin') THEN
                RETURN;
            END IF;
            SELECT t.status, t.assignee_id INTO current_task FROM work.tasks t WHERE t.id = task FOR UPDATE;
            IF NOT FOUND OR current_task.status NOT IN ('in_progress', 'rework', 'pending_review') THEN
                RETURN;
            END IF;
            SELECT a.ordinal, a.reward_cents INTO current_assignment FROM work.task_assignments a
                WHERE a.task_id = task AND a.investigator_id = current_task.assignee_id ORDER BY a.ordinal DESC LIMIT 1;
            IF NOT FOUND THEN
                RETURN;
            END IF;
            SELECT r.cents INTO previous FROM billing.reward_adjustments r
                WHERE r.task_id = task AND r.assignment = current_assignment.ordinal ORDER BY r.id DESC LIMIT 1;
            INSERT INTO billing.reward_adjustments (task_id, assignment, actor_id, cents, reason)
            VALUES (task, current_assignment.ordinal, identity.actor_id(), amount, explanation);
            RETURN QUERY SELECT current_assignment.ordinal, coalesce(previous, current_assignment.reward_cents), amount;
        END;
        $$;

        CREATE FUNCTION billing.reward_override(task uuid, ordinal integer) RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT r.cents FROM billing.reward_adjustments r JOIN work.tasks t ON t.id = r.task_id
            WHERE t.id = task AND r.assignment = ordinal AND identity.has_role('insurer_staff')
              AND identity.local_org(t.insurer_id)
            ORDER BY r.id DESC LIMIT 1;
        $$;
        CREATE FUNCTION billing.financial_orgs() RETURNS TABLE (id uuid, name text, kind text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT o.id, o.name, o.kind FROM identity.organizations o
            WHERE o.kind IN ('insurer', 'investigator') AND (
                identity.has_role('platform_admin') OR (identity.has_role('finance') AND EXISTS (
                    SELECT 1 FROM identity.organizations platform
                    WHERE platform.id = identity.organization_id() AND platform.kind = 'platform'
                ))) ORDER BY o.name, o.id;
        $$;
        REVOKE ALL ON FUNCTION billing.adjust_reward(uuid, bigint, text), billing.reward_override(uuid, integer) FROM PUBLIC;
        REVOKE ALL ON FUNCTION billing.financial_orgs() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION billing.financial_orgs() TO investigation_runtime;
        GRANT EXECUTE ON FUNCTION billing.adjust_reward(uuid, bigint, text), billing.reward_override(uuid, integer)
            TO investigation_runtime;
    """)


def downgrade():
    op.execute("""
        DROP FUNCTION billing.adjust_reward(uuid, bigint, text), billing.reward_override(uuid, integer), billing.financial_orgs();
        DROP TABLE billing.reward_adjustments;
        DROP POLICY organization_price_manage ON work.organization_prices;
        DROP POLICY investigator_rate_manage ON work.investigator_rates;
        REVOKE SELECT, INSERT, UPDATE (cents) ON work.organization_prices, work.investigator_rates
            FROM investigation_runtime;
        DROP INDEX billing.fee_completed, billing.fee_insurer_completed, billing.fee_company_completed, billing.fee_worker_completed;
        REVOKE SELECT ON billing.normal_fees FROM investigation_runtime;
        DROP POLICY fee_read ON billing.normal_fees;
    """)
