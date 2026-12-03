from alembic import op

revision = "0007_audit_source"
down_revision = "0006_report_grants"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE identity.audit_events
            ADD COLUMN source_ip text,
            ADD COLUMN user_agent text;

        -- 安全审计角色的行级安全读不到账号与机构名称；这里以定义者权限拼好名称后返回，入口仍校验角色。
        CREATE FUNCTION identity.audit_overview(
            filter_result text, filter_action text, filter_actor uuid, page_offset integer, page_limit integer
        ) RETURNS TABLE (
            id uuid, actor_id uuid, actor_login text, organization_id uuid, organization_name text,
            resource_id uuid, resource_label text, action text, result text, request_id uuid,
            details jsonb, occurred_at timestamptz, source_ip text, user_agent text, total bigint
        ) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT a.id, a.actor_id, u.login, a.organization_id, o.name, a.resource_id,
                   coalesce(t.task_number, ft.task_number, vt.task_number, ru.login, ro.name, a.resource_id::text),
                   a.action, a.result, a.request_id, a.details, a.occurred_at, a.source_ip, a.user_agent,
                   count(*) OVER () AS total
            FROM identity.audit_events a
            LEFT JOIN identity.users u ON u.id = a.actor_id
            LEFT JOIN identity.organizations o ON o.id = a.organization_id
            LEFT JOIN work.tasks t ON t.id = a.resource_id
            LEFT JOIN reports.attachments f ON f.id = a.resource_id
            LEFT JOIN work.tasks ft ON ft.id = f.task_id
            LEFT JOIN reports.versions v ON v.id = a.resource_id
            LEFT JOIN work.tasks vt ON vt.id = v.task_id
            LEFT JOIN identity.users ru ON ru.id = a.resource_id
            LEFT JOIN identity.organizations ro ON ro.id = a.resource_id
            WHERE identity.has_role('security_auditor')
              AND (filter_result IS NULL OR a.result = filter_result)
              AND (filter_action IS NULL OR a.action = filter_action)
              AND (filter_actor IS NULL OR a.actor_id = filter_actor)
            ORDER BY a.occurred_at DESC, a.id
            OFFSET page_offset LIMIT page_limit
        $$;

        CREATE FUNCTION identity.audit_facets() RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT jsonb_build_object(
                'actions', coalesce((
                    SELECT jsonb_agg(DISTINCT a.action ORDER BY a.action) FROM identity.audit_events a
                ), '[]'::jsonb),
                'actors', coalesce((
                    SELECT jsonb_agg(jsonb_build_object('id', x.actor_id, 'login', u.login, 'organization', o.name)
                                     ORDER BY u.login, x.actor_id)
                    FROM (SELECT DISTINCT actor_id FROM identity.audit_events) x
                    JOIN identity.users u ON u.id = x.actor_id
                    JOIN identity.organizations o ON o.id = u.organization_id
                ), '[]'::jsonb)
            ) WHERE identity.has_role('security_auditor');
        $$;
        REVOKE ALL ON FUNCTION identity.audit_overview(text, text, uuid, integer, integer),
            identity.audit_facets() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION identity.audit_overview(text, text, uuid, integer, integer),
            identity.audit_facets() TO investigation_runtime;

        -- 登录成功即清零该账号的尝试计数：限流只针对连续失败，开启验证器的账号一次登录发两个请求也不会被误拦。
        CREATE FUNCTION auth.clear_attempts(subject_key text) RETURNS void
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            DELETE FROM auth.login_limits WHERE subject = subject_key;
        $$;
        REVOKE ALL ON FUNCTION auth.clear_attempts(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION auth.clear_attempts(text) TO investigation_runtime;
    """)


def downgrade():
    op.execute("""
        DROP FUNCTION identity.audit_overview(text, text, uuid, integer, integer), identity.audit_facets();
        DROP FUNCTION auth.clear_attempts(text);
        ALTER TABLE identity.audit_events DROP COLUMN source_ip, DROP COLUMN user_agent;
    """)
