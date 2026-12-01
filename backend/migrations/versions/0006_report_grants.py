from alembic import op

revision = "0006_report_grants"
down_revision = "0005_billing"
branch_labels = None
depends_on = None


def read_policies(allow_supervisor):
    supervisor = " OR reports.can_read_supervisor(task_id)" if allow_supervisor else ""
    op.execute(f"""
        ALTER POLICY version_read ON reports.versions USING (
            (identity.has_role('insurer_staff') AND identity.local_org(insurer_id))
            OR (identity.has_role('investigator') AND author_id = identity.actor_id()
                AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()))
            {supervisor}
        );
        ALTER POLICY attachment_read ON reports.attachments USING (
            (((identity.has_role('insurer_staff') AND identity.local_org(insurer_id)) {supervisor})
                AND EXISTS (SELECT 1 FROM reports.version_files f WHERE f.attachment_id = id))
            OR (identity.has_role('investigator') AND uploaded_by = identity.actor_id()
                AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()))
        );
    """)


def upgrade():
    op.execute("""
        CREATE TABLE reports.supervisor_grants (
            task_id uuid NOT NULL REFERENCES work.tasks (id),
            user_id uuid NOT NULL REFERENCES identity.users (id),
            PRIMARY KEY (task_id, user_id)
        );
        ALTER TABLE reports.supervisor_grants ENABLE ROW LEVEL SECURITY;
        CREATE FUNCTION reports.can_read_supervisor(task uuid) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT identity.has_role('supervisor') AND EXISTS (
                SELECT 1 FROM reports.supervisor_grants g JOIN work.tasks t ON t.id = g.task_id
                WHERE t.id = task AND identity.local_org(t.investigator_org_id) AND g.user_id = identity.actor_id()
            );
        $$;
        CREATE FUNCTION reports.preview_candidates(task uuid) RETURNS TABLE (id uuid, login text, granted boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT u.id, u.login, g.user_id IS NOT NULL
            FROM work.tasks t JOIN identity.users u ON u.organization_id = t.investigator_org_id
            LEFT JOIN reports.supervisor_grants g ON g.task_id = t.id AND g.user_id = u.id
            WHERE t.id = task AND t.published_at IS NOT NULL AND identity.has_role('platform_admin') AND (
                g.user_id IS NOT NULL OR (u.active AND EXISTS (
                    SELECT 1 FROM identity.user_roles ur WHERE ur.user_id = u.id AND ur.role = 'supervisor'
                ))
            ) ORDER BY u.login;
        $$;
        CREATE FUNCTION reports.change_preview(task uuid, recipient uuid, enabled boolean) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT identity.has_role('platform_admin') OR identity.actor_id() = recipient OR NOT EXISTS (
                SELECT 1 FROM reports.preview_candidates(task) p WHERE p.id = recipient
            ) OR (enabled AND NOT EXISTS (
                SELECT 1 FROM identity.users u JOIN identity.user_roles r ON r.user_id = u.id
                WHERE u.id = recipient AND u.active AND r.role = 'supervisor'
            )) THEN
                RETURN false;
            END IF;
            IF enabled THEN
                INSERT INTO reports.supervisor_grants VALUES (task, recipient) ON CONFLICT DO NOTHING;
            ELSE
                DELETE FROM reports.supervisor_grants WHERE task_id = task AND user_id = recipient;
            END IF;
            RETURN true;
        END;
        $$;
        REVOKE ALL ON FUNCTION reports.can_read_supervisor(uuid), reports.preview_candidates(uuid),
            reports.change_preview(uuid, uuid, boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION reports.can_read_supervisor(uuid), reports.preview_candidates(uuid),
            reports.change_preview(uuid, uuid, boolean) TO investigation_runtime;
    """)
    read_policies(True)


def downgrade():
    read_policies(False)
    op.execute("""
        DROP FUNCTION reports.change_preview(uuid, uuid, boolean), reports.preview_candidates(uuid),
            reports.can_read_supervisor(uuid);
        DROP TABLE reports.supervisor_grants;
    """)
