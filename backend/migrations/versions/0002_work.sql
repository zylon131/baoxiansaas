CREATE SCHEMA work;
REVOKE ALL ON SCHEMA work FROM PUBLIC;
GRANT USAGE ON SCHEMA work TO investigation_runtime;

CREATE TABLE work.hospitals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 120),
    active boolean NOT NULL DEFAULT true
);

CREATE TABLE work.hospital_coverage (
    organization_id uuid NOT NULL,
    organization_kind text GENERATED ALWAYS AS ('investigator'::text) STORED,
    investigator_id uuid NOT NULL,
    hospital_id uuid NOT NULL REFERENCES work.hospitals (id),
    PRIMARY KEY (investigator_id, hospital_id),
    FOREIGN KEY (investigator_id, organization_id, organization_kind)
        REFERENCES identity.users (id, organization_id, organization_kind)
);

CREATE TABLE work.cases (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    insurer_id uuid NOT NULL,
    insurer_kind text GENERATED ALWAYS AS ('insurer'::text) STORED,
    owner_id uuid NOT NULL,
    case_number text NOT NULL CHECK (length(case_number) BETWEEN 1 AND 80),
    accident_date date,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, insurer_id),
    UNIQUE (insurer_id, case_number),
    FOREIGN KEY (owner_id, insurer_id, insurer_kind)
        REFERENCES identity.users (id, organization_id, organization_kind)
);

CREATE TABLE work.injured (
    id uuid PRIMARY KEY,
    case_id uuid NOT NULL,
    insurer_id uuid NOT NULL,
    hospital_id uuid NOT NULL REFERENCES work.hospitals (id),
    sealed_fields jsonb NOT NULL CHECK (jsonb_typeof(sealed_fields) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, case_id, insurer_id),
    FOREIGN KEY (case_id, insurer_id) REFERENCES work.cases (id, insurer_id)
);

CREATE TABLE work.organization_prices (
    organization_id uuid NOT NULL,
    organization_kind text NOT NULL CHECK (organization_kind IN ('insurer', 'investigator')),
    task_type text NOT NULL CHECK (task_type IN ('initial', 'follow_up', 'discharge')),
    cents bigint NOT NULL CHECK (cents >= 0),
    PRIMARY KEY (organization_id, task_type),
    FOREIGN KEY (organization_id, organization_kind) REFERENCES identity.organizations (id, kind)
);

CREATE TABLE work.investigator_rates (
    organization_id uuid NOT NULL,
    organization_kind text GENERATED ALWAYS AS ('investigator'::text) STORED,
    investigator_id uuid NOT NULL,
    task_type text NOT NULL CHECK (task_type IN ('initial', 'follow_up', 'discharge')),
    cents bigint NOT NULL CHECK (cents >= 0),
    PRIMARY KEY (investigator_id, task_type),
    FOREIGN KEY (investigator_id, organization_id, organization_kind)
        REFERENCES identity.users (id, organization_id, organization_kind)
);

CREATE TABLE work.tasks (
    id uuid PRIMARY KEY,
    task_number text GENERATED ALWAYS AS ('T-' || replace(id::text, '-', '')) STORED UNIQUE,
    insurer_id uuid NOT NULL,
    case_id uuid NOT NULL,
    injured_id uuid NOT NULL,
    hospital_id uuid NOT NULL REFERENCES work.hospitals (id),
    investigator_org_id uuid NOT NULL,
    investigator_kind text GENERATED ALWAYS AS ('investigator'::text) STORED,
    assignee_id uuid,
    task_type text NOT NULL CHECK (task_type IN ('initial', 'follow_up', 'discharge')),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'pending_dispatch', 'in_progress', 'pending_review', 'rework', 'completed', 'ended', 'cancelled'
    )),
    due_at timestamptz NOT NULL,
    sealed_fields jsonb NOT NULL CHECK (jsonb_typeof(sealed_fields) = 'object'),
    cancellation jsonb CHECK (jsonb_typeof(cancellation) = 'object'),
    insurance_cents bigint CHECK (insurance_cents >= 0),
    service_cents bigint CHECK (service_cents >= 0),
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, investigator_org_id),
    CHECK ((insurance_cents IS NULL) = (service_cents IS NULL)),
    CHECK ((insurance_cents IS NULL) = (published_at IS NULL)),
    CHECK (status IN ('draft', 'cancelled') OR published_at IS NOT NULL),
    CHECK (status NOT IN ('in_progress', 'pending_review', 'rework', 'completed', 'ended') OR assignee_id IS NOT NULL),
    CHECK (status <> 'draft' OR (published_at IS NULL AND assignee_id IS NULL)),
    CHECK ((cancellation IS NOT NULL) = (status = 'cancelled')),
    FOREIGN KEY (injured_id, case_id, insurer_id) REFERENCES work.injured (id, case_id, insurer_id),
    FOREIGN KEY (insurer_id, investigator_org_id) REFERENCES identity.partnerships (insurer_id, investigator_id),
    FOREIGN KEY (assignee_id, investigator_org_id, investigator_kind)
        REFERENCES identity.users (id, organization_id, organization_kind)
);

CREATE INDEX task_duplicate_lookup ON work.tasks (injured_id, hospital_id, task_type, status);
CREATE INDEX task_insurer_lookup ON work.tasks (insurer_id, created_at DESC);
CREATE INDEX task_company_lookup ON work.tasks (investigator_org_id, created_at DESC) WHERE published_at IS NOT NULL;
CREATE INDEX task_assignee_lookup ON work.tasks (assignee_id, created_at DESC) WHERE assignee_id IS NOT NULL;

CREATE TABLE work.task_assignments (
    task_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    organization_kind text GENERATED ALWAYS AS ('investigator'::text) STORED,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    investigator_id uuid NOT NULL,
    assigned_by uuid NOT NULL,
    reward_cents bigint NOT NULL CHECK (reward_cents >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, ordinal),
    FOREIGN KEY (task_id, organization_id) REFERENCES work.tasks (id, investigator_org_id),
    FOREIGN KEY (investigator_id, organization_id, organization_kind)
        REFERENCES identity.users (id, organization_id, organization_kind),
    FOREIGN KEY (assigned_by, organization_id, organization_kind)
        REFERENCES identity.users (id, organization_id, organization_kind)
);

CREATE TABLE work.task_history (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES work.tasks (id),
    actor_id uuid NOT NULL REFERENCES identity.users (id),
    action text NOT NULL,
    previous_status text,
    status text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX task_history_lookup ON work.task_history (task_id, created_at, id);

ALTER TABLE work.hospitals ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.hospital_coverage ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.injured ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.task_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.task_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.organization_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.investigator_rates ENABLE ROW LEVEL SECURITY;

CREATE POLICY hospital_read ON work.hospitals FOR SELECT USING (
    identity.has_role('platform_admin') OR
    (active AND (identity.has_role('insurer_staff') OR identity.has_role('supervisor') OR identity.has_role('investigator')))
);
CREATE POLICY hospital_insert ON work.hospitals FOR INSERT WITH CHECK (identity.has_role('platform_admin'));
CREATE POLICY hospital_update ON work.hospitals FOR UPDATE
    USING (identity.has_role('platform_admin')) WITH CHECK (identity.has_role('platform_admin'));

CREATE POLICY coverage_manage ON work.hospital_coverage FOR ALL
    USING (identity.has_role('supervisor') AND identity.local_org(organization_id))
    WITH CHECK (identity.has_role('supervisor') AND identity.local_org(organization_id));

CREATE POLICY case_owner ON work.cases FOR ALL
    USING (identity.has_role('insurer_staff') AND identity.local_org(insurer_id))
    WITH CHECK (identity.has_role('insurer_staff') AND identity.local_org(insurer_id));
CREATE POLICY injury_owner ON work.injured FOR ALL
    USING (identity.has_role('insurer_staff') AND identity.local_org(insurer_id))
    WITH CHECK (identity.has_role('insurer_staff') AND identity.local_org(insurer_id));

CREATE POLICY task_read ON work.tasks FOR SELECT USING (
    (identity.has_role('insurer_staff') AND identity.local_org(insurer_id))
    OR (published_at IS NOT NULL AND identity.has_role('platform_admin'))
    OR (published_at IS NOT NULL AND identity.has_role('supervisor') AND identity.local_org(investigator_org_id))
    OR (status IN ('in_progress', 'pending_review', 'rework') AND identity.has_role('investigator')
        AND identity.local_org(investigator_org_id) AND assignee_id = identity.actor_id())
);
CREATE POLICY task_insert ON work.tasks FOR INSERT WITH CHECK (
    identity.has_role('insurer_staff') AND identity.local_org(insurer_id) AND status = 'draft'
);
CREATE POLICY task_insurer_change ON work.tasks FOR UPDATE
    USING (identity.has_role('insurer_staff') AND identity.local_org(insurer_id))
    WITH CHECK (identity.has_role('insurer_staff') AND identity.local_org(insurer_id));
CREATE POLICY task_supervisor_change ON work.tasks FOR UPDATE
    USING (identity.has_role('supervisor') AND identity.local_org(investigator_org_id)
        AND status IN ('pending_dispatch', 'in_progress', 'rework'))
    WITH CHECK (identity.has_role('supervisor') AND identity.local_org(investigator_org_id)
        AND status IN ('in_progress', 'rework'));

CREATE POLICY assignment_read ON work.task_assignments FOR SELECT USING (
    identity.has_role('supervisor') AND identity.local_org(organization_id)
);
CREATE POLICY assignment_append ON work.task_assignments FOR INSERT WITH CHECK (
    identity.has_role('supervisor') AND identity.local_org(organization_id) AND assigned_by = identity.actor_id()
);
CREATE POLICY history_read ON work.task_history FOR SELECT USING (
    (identity.has_role('insurer_staff') OR identity.has_role('supervisor') OR identity.has_role('platform_admin'))
    AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.id = task_id)
);
CREATE POLICY history_append ON work.task_history FOR INSERT WITH CHECK (
    actor_id = identity.actor_id() AND EXISTS (
        SELECT 1 FROM work.tasks t WHERE t.id = task_id AND (
            (identity.has_role('insurer_staff') AND identity.local_org(t.insurer_id))
            OR (identity.has_role('supervisor') AND identity.local_org(t.investigator_org_id))
        )
    )
);

GRANT SELECT, INSERT, UPDATE (name, active) ON work.hospitals TO investigation_runtime;
GRANT SELECT, INSERT, DELETE ON work.hospital_coverage TO investigation_runtime;
GRANT SELECT, INSERT, UPDATE (case_number, accident_date) ON work.cases TO investigation_runtime;
GRANT SELECT, INSERT, UPDATE (hospital_id, sealed_fields) ON work.injured TO investigation_runtime;
GRANT SELECT, INSERT, UPDATE (status, assignee_id, insurance_cents, service_cents, published_at, cancellation,
                             hospital_id, investigator_org_id, task_type, due_at, sealed_fields)
    ON work.tasks TO investigation_runtime;
GRANT SELECT, INSERT ON work.task_assignments, work.task_history TO investigation_runtime;

CREATE FUNCTION work.active_partners()
RETURNS TABLE (id uuid, name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT company.id, company.name
    FROM identity.partnerships p JOIN identity.organizations company ON company.id = p.investigator_id
    JOIN identity.organizations insurer ON insurer.id = p.insurer_id
    WHERE identity.has_role('insurer_staff') AND identity.local_org(p.insurer_id)
      AND p.active AND company.active AND insurer.active ORDER BY company.name;
$$;

CREATE FUNCTION work.lock_partnership(company uuid) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM identity.partnerships p
        JOIN identity.organizations i ON i.id = p.insurer_id
        JOIN identity.organizations c ON c.id = p.investigator_id
        WHERE identity.has_role('insurer_staff') AND identity.local_org(p.insurer_id)
          AND p.investigator_id = company AND p.active AND i.active AND c.active
        FOR SHARE OF p, i, c
    );
$$;

CREATE FUNCTION work.lock_active_hospital(hospital uuid) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM work.hospitals
        WHERE id = hospital AND active AND (identity.has_role('insurer_staff') OR identity.has_role('supervisor'))
        FOR SHARE
    );
$$;

CREATE FUNCTION work.publish_prices(company uuid, kind text)
RETURNS TABLE (insurance_cents bigint, service_cents bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT insurer.cents, service.cents
    FROM work.organization_prices insurer
    JOIN work.organization_prices service ON service.organization_id = company
         AND service.organization_kind = 'investigator' AND service.task_type = kind
    JOIN identity.partnerships p ON p.insurer_id = insurer.organization_id AND p.investigator_id = company
    WHERE identity.has_role('insurer_staff') AND identity.local_org(insurer.organization_id)
      AND insurer.organization_kind = 'insurer' AND insurer.task_type = kind AND p.active;
$$;

CREATE FUNCTION work.investigator_rate(account uuid, kind text) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT p.cents FROM work.investigator_rates p
    WHERE identity.has_role('supervisor') AND identity.local_org(p.organization_id)
      AND p.investigator_id = account AND p.task_type = kind;
$$;

CREATE FUNCTION work.assigned_contact(task uuid)
RETURNS TABLE (injured_id uuid, insurer_id uuid, sealed_fields jsonb)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT i.id, i.insurer_id, i.sealed_fields
    FROM work.tasks t JOIN work.injured i ON i.id = t.injured_id AND i.insurer_id = t.insurer_id
    WHERE t.id = task AND identity.has_role('investigator') AND identity.local_org(t.investigator_org_id)
      AND t.assignee_id = identity.actor_id() AND t.status IN ('in_progress', 'pending_review', 'rework');
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA work FROM PUBLIC;
GRANT EXECUTE ON FUNCTION work.active_partners(), work.lock_partnership(uuid), work.lock_active_hospital(uuid),
    work.publish_prices(uuid, text),
    work.investigator_rate(uuid, text), work.assigned_contact(uuid) TO investigation_runtime;
