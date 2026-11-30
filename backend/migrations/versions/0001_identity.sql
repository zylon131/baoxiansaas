CREATE SCHEMA identity;
CREATE SCHEMA auth;
REVOKE ALL ON SCHEMA identity, auth FROM PUBLIC;
GRANT USAGE ON SCHEMA identity, auth TO investigation_runtime;

CREATE TABLE identity.organizations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL CHECK (kind IN ('platform', 'insurer', 'investigator')),
    name text NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 120),
    active boolean NOT NULL DEFAULT true,
    UNIQUE (id, kind)
);

CREATE UNIQUE INDEX single_platform ON identity.organizations (kind) WHERE kind = 'platform';

CREATE TABLE identity.users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    organization_kind text NOT NULL,
    login text NOT NULL UNIQUE CHECK (login ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'),
    active boolean NOT NULL DEFAULT true,
    FOREIGN KEY (organization_id, organization_kind) REFERENCES identity.organizations (id, kind),
    UNIQUE (id, organization_id, organization_kind)
);

CREATE TABLE identity.user_roles (
    user_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    organization_kind text NOT NULL,
    role text NOT NULL,
    PRIMARY KEY (user_id, role),
    FOREIGN KEY (user_id, organization_id, organization_kind)
        REFERENCES identity.users (id, organization_id, organization_kind),
    CHECK (
        (organization_kind = 'platform' AND role IN ('platform_admin', 'security_auditor', 'finance')) OR
        (organization_kind = 'insurer' AND role IN ('insurer_staff', 'finance')) OR
        (organization_kind = 'investigator' AND role IN ('supervisor', 'investigator', 'finance'))
    )
);

CREATE TABLE identity.partnerships (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    insurer_id uuid NOT NULL,
    investigator_id uuid NOT NULL,
    insurer_kind text GENERATED ALWAYS AS ('insurer'::text) STORED,
    investigator_kind text GENERATED ALWAYS AS ('investigator'::text) STORED,
    active boolean NOT NULL DEFAULT true,
    FOREIGN KEY (insurer_id, insurer_kind) REFERENCES identity.organizations (id, kind),
    FOREIGN KEY (investigator_id, investigator_kind) REFERENCES identity.organizations (id, kind),
    UNIQUE (insurer_id, investigator_id)
);

CREATE TABLE identity.audit_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id uuid NOT NULL REFERENCES identity.users (id),
    organization_id uuid NOT NULL REFERENCES identity.organizations (id),
    resource_id uuid NOT NULL,
    action text NOT NULL,
    result text NOT NULL CHECK (result IN ('success', 'denied')),
    request_id uuid NOT NULL,
    details jsonb NOT NULL DEFAULT '{}',
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE auth.credentials (
    user_id uuid PRIMARY KEY REFERENCES identity.users (id),
    password_hash text NOT NULL,
    totp_seed_ciphertext bytea,
    last_totp_step bigint
);

CREATE TABLE auth.sessions (
    token_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES identity.users (id),
    mfa_verified boolean NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX sessions_user ON auth.sessions (user_id);
CREATE INDEX sessions_expiry ON auth.sessions (expires_at);

CREATE TABLE auth.login_limits (
    subject text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    attempts integer NOT NULL
);
CREATE INDEX login_limits_window ON auth.login_limits (window_start);

CREATE FUNCTION identity.actor_id() RETURNS uuid LANGUAGE sql STABLE
    RETURN nullif(current_setting('identity.actor_id', true), '')::uuid;

CREATE FUNCTION identity.organization_id() RETURNS uuid LANGUAGE sql STABLE
    RETURN nullif(current_setting('identity.organization_id', true), '')::uuid;

CREATE FUNCTION identity.has_role(expected text) RETURNS boolean LANGUAGE sql STABLE
    RETURN identity.actor_id() IS NOT NULL AND identity.organization_id() IS NOT NULL
        AND coalesce(expected = ANY (string_to_array(current_setting('identity.roles', true), ',')), false);

CREATE FUNCTION identity.local_org(expected uuid) RETURNS boolean LANGUAGE sql STABLE
    RETURN identity.actor_id() IS NOT NULL AND coalesce(expected = identity.organization_id(), false);

ALTER TABLE identity.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.user_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.partnerships ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.audit_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY organization_read ON identity.organizations FOR SELECT USING (
    identity.has_role('platform_admin') OR identity.local_org(id)
);
CREATE POLICY organization_create ON identity.organizations FOR INSERT
    WITH CHECK (identity.has_role('platform_admin') AND kind <> 'platform');
CREATE POLICY organization_change ON identity.organizations FOR UPDATE
    USING (identity.has_role('platform_admin') AND kind <> 'platform')
    WITH CHECK (identity.has_role('platform_admin') AND kind <> 'platform');

CREATE POLICY user_read ON identity.users FOR SELECT USING (
    identity.has_role('platform_admin') OR
    (identity.local_org(organization_id) AND (id = identity.actor_id() OR identity.has_role('supervisor')))
);
CREATE POLICY user_create ON identity.users FOR INSERT WITH CHECK (
    identity.has_role('platform_admin') OR (identity.has_role('supervisor') AND identity.local_org(organization_id))
);
CREATE POLICY user_change ON identity.users FOR UPDATE USING (
    identity.has_role('platform_admin') OR (identity.has_role('supervisor') AND identity.local_org(organization_id))
) WITH CHECK (
    identity.has_role('platform_admin') OR (identity.has_role('supervisor') AND identity.local_org(organization_id))
);

CREATE POLICY role_read ON identity.user_roles FOR SELECT USING (
    identity.has_role('platform_admin') OR
    (identity.local_org(organization_id) AND (user_id = identity.actor_id() OR identity.has_role('supervisor')))
);
CREATE POLICY role_create ON identity.user_roles FOR INSERT WITH CHECK (
    user_id <> identity.actor_id() AND role <> 'platform_admin' AND (
        identity.has_role('platform_admin') OR
        (role = 'investigator' AND identity.has_role('supervisor') AND identity.local_org(organization_id))
    )
);
CREATE POLICY role_remove ON identity.user_roles FOR DELETE USING (
    user_id <> identity.actor_id() AND role <> 'platform_admin' AND identity.has_role('platform_admin')
);

CREATE POLICY partnership_read ON identity.partnerships FOR SELECT USING (
    identity.has_role('platform_admin') OR (
        active AND (identity.local_org(insurer_id) OR identity.local_org(investigator_id))
    )
);
CREATE POLICY partnership_create ON identity.partnerships FOR INSERT WITH CHECK (identity.has_role('platform_admin'));
CREATE POLICY partnership_change ON identity.partnerships FOR UPDATE
    USING (identity.has_role('platform_admin')) WITH CHECK (identity.has_role('platform_admin'));

CREATE POLICY audit_read ON identity.audit_events FOR SELECT USING (identity.has_role('security_auditor'));
CREATE POLICY audit_append ON identity.audit_events FOR INSERT
    WITH CHECK (actor_id = identity.actor_id() AND (
        identity.local_org(organization_id) OR identity.has_role('platform_admin')
    ));

GRANT SELECT, INSERT, UPDATE (name, active) ON identity.organizations TO investigation_runtime;
GRANT SELECT, INSERT, UPDATE (active) ON identity.users TO investigation_runtime;
GRANT SELECT, INSERT, DELETE ON identity.user_roles TO investigation_runtime;
GRANT SELECT, INSERT, UPDATE (active) ON identity.partnerships TO investigation_runtime;
GRANT SELECT, INSERT ON identity.audit_events TO investigation_runtime;

CREATE FUNCTION auth.role_codes(account uuid) RETURNS text[]
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT coalesce(array_agg(role ORDER BY role), ARRAY[]::text[])
    FROM identity.user_roles WHERE user_id = account;
$$;

CREATE FUNCTION auth.login_info(account_login text)
RETURNS TABLE (user_id uuid, password_hash text, totp_seed_ciphertext bytea, mfa_required boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT u.id, c.password_hash, c.totp_seed_ciphertext,
        auth.role_codes(u.id) && ARRAY['platform_admin', 'supervisor', 'security_auditor']
    FROM identity.users u JOIN identity.organizations o ON o.id = u.organization_id
    JOIN auth.credentials c ON c.user_id = u.id
    WHERE u.login = account_login AND u.active AND o.active;
$$;

CREATE FUNCTION auth.store_initial_credential(account uuid, digest text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    INSERT INTO auth.credentials (user_id, password_hash)
    SELECT id, digest FROM identity.users
    WHERE id = account AND (identity.has_role('platform_admin') OR (
        identity.has_role('supervisor') AND identity.local_org(organization_id)
        AND auth.role_codes(id) = ARRAY['investigator']
    ));
$$;

CREATE FUNCTION auth.consume_totp(account uuid, verified_step bigint) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH consumed AS (
        UPDATE auth.credentials SET last_totp_step = verified_step WHERE user_id = account
        AND (last_totp_step IS NULL OR last_totp_step < verified_step) RETURNING user_id
    ) SELECT EXISTS (SELECT 1 FROM consumed);
$$;

CREATE FUNCTION auth.record_attempt(subject_key text, threshold integer) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    INSERT INTO auth.login_limits AS limits (subject, window_start, attempts)
    VALUES (subject_key, now(), 1)
    ON CONFLICT (subject) DO UPDATE SET
      attempts = CASE WHEN limits.window_start <= now() - interval '5 minutes'
          THEN 1 ELSE least(limits.attempts + 1, threshold + 1) END,
      window_start = CASE WHEN limits.window_start <= now() - interval '5 minutes'
          THEN now() ELSE limits.window_start END
    RETURNING attempts <= threshold;
$$;

CREATE FUNCTION auth.open_session(account uuid, digest text, verified boolean) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    INSERT INTO auth.sessions (user_id, token_hash, mfa_verified, expires_at)
    SELECT u.id, digest, verified, now() + interval '8 hours'
    FROM identity.users u JOIN identity.organizations o ON o.id = u.organization_id
    WHERE u.id = account AND u.active AND o.active
    FOR SHARE OF u, o;
$$;

CREATE FUNCTION auth.session_actor(digest text)
RETURNS TABLE (id uuid, organization_id uuid, organization_kind text, login text, roles text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT u.id, u.organization_id, u.organization_kind, u.login, r.roles
    FROM auth.sessions s JOIN identity.users u ON u.id = s.user_id
    JOIN identity.organizations o ON o.id = u.organization_id
    CROSS JOIN LATERAL (SELECT auth.role_codes(u.id) AS roles) r
    WHERE s.token_hash = digest AND s.expires_at > now() AND u.active AND o.active
    AND cardinality(r.roles) > 0
    AND (s.mfa_verified OR NOT (r.roles && ARRAY['platform_admin', 'supervisor', 'security_auditor']));
$$;

CREATE FUNCTION auth.close_session(digest text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    DELETE FROM auth.sessions WHERE token_hash = digest;
$$;

CREATE FUNCTION auth.revoke_user_sessions(account uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    DELETE FROM auth.sessions WHERE user_id = account AND (
      identity.has_role('platform_admin') OR (
        identity.has_role('supervisor') AND EXISTS (
            SELECT 1 FROM identity.users u WHERE u.id = account AND identity.local_org(u.organization_id)
            AND auth.role_codes(u.id) = ARRAY['investigator']
        )
      )
    );
$$;

CREATE FUNCTION auth.revoke_organization_sessions(organization uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    DELETE FROM auth.sessions s USING identity.users u
    WHERE s.user_id = u.id AND u.organization_id = organization AND identity.has_role('platform_admin');
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA auth FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.login_info(text), auth.store_initial_credential(uuid, text),
    auth.consume_totp(uuid, bigint), auth.record_attempt(text, integer),
    auth.open_session(uuid, text, boolean), auth.session_actor(text), auth.close_session(text),
    auth.revoke_user_sessions(uuid), auth.revoke_organization_sessions(uuid) TO investigation_runtime;
