CREATE SCHEMA reports;
CREATE SCHEMA billing;
REVOKE ALL ON SCHEMA reports, billing FROM PUBLIC;
GRANT USAGE ON SCHEMA reports, billing TO investigation_runtime;

ALTER TABLE work.tasks ADD CONSTRAINT work_tasks_id_insurer UNIQUE (id, insurer_id);

CREATE TABLE reports.attachments (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL,
    insurer_id uuid NOT NULL,
    uploaded_by uuid NOT NULL REFERENCES identity.users (id),
    status text NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
    media_type text NOT NULL CHECK (media_type IN ('image/jpeg', 'image/png', 'application/pdf')),
    byte_size bigint NOT NULL CHECK (byte_size > 0),
    object_id text NOT NULL UNIQUE,
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, task_id, insurer_id),
    FOREIGN KEY (task_id, insurer_id) REFERENCES work.tasks (id, insurer_id)
);

CREATE TABLE reports.versions (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL,
    insurer_id uuid NOT NULL,
    author_id uuid NOT NULL REFERENCES identity.users (id),
    version_no integer NOT NULL CHECK (version_no > 0),
    outcome text NOT NULL CHECK (outcome IN ('all', 'partial', 'unavailable')),
    sealed_fields jsonb NOT NULL CHECK (jsonb_typeof(sealed_fields) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (task_id, version_no),
    UNIQUE (id, task_id, insurer_id),
    FOREIGN KEY (task_id, insurer_id) REFERENCES work.tasks (id, insurer_id)
);

CREATE TABLE reports.version_files (
    version_id uuid NOT NULL,
    attachment_id uuid NOT NULL,
    task_id uuid NOT NULL,
    insurer_id uuid NOT NULL,
    PRIMARY KEY (version_id, attachment_id),
    FOREIGN KEY (version_id, task_id, insurer_id) REFERENCES reports.versions (id, task_id, insurer_id),
    FOREIGN KEY (attachment_id, task_id, insurer_id) REFERENCES reports.attachments (id, task_id, insurer_id)
);

CREATE TABLE reports.reviews (
    version_id uuid PRIMARY KEY,
    task_id uuid NOT NULL,
    insurer_id uuid NOT NULL,
    reviewer_id uuid NOT NULL REFERENCES identity.users (id),
    decision text NOT NULL CHECK (decision IN ('approve', 'reject', 'close_unavailable')),
    reason jsonb CHECK (jsonb_typeof(reason) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (decision = 'approve' OR reason IS NOT NULL),
    FOREIGN KEY (version_id, task_id, insurer_id) REFERENCES reports.versions (id, task_id, insurer_id)
);

CREATE TABLE billing.normal_fees (
    task_id uuid PRIMARY KEY,
    insurer_id uuid NOT NULL,
    investigator_org_id uuid NOT NULL,
    investigator_id uuid NOT NULL REFERENCES identity.users (id),
    task_type text NOT NULL CHECK (task_type IN ('initial', 'follow_up', 'discharge')),
    insurance_cents bigint NOT NULL CHECK (insurance_cents >= 0),
    service_cents bigint NOT NULL CHECK (service_cents >= 0),
    reward_cents bigint NOT NULL CHECK (reward_cents >= 0),
    completed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (task_id, insurer_id) REFERENCES work.tasks (id, insurer_id),
    FOREIGN KEY (task_id, investigator_org_id) REFERENCES work.tasks (id, investigator_org_id)
);

CREATE POLICY task_investigator_submit ON work.tasks FOR UPDATE
    USING (identity.has_role('investigator') AND identity.local_org(investigator_org_id)
           AND assignee_id = identity.actor_id() AND status IN ('in_progress', 'rework'))
    WITH CHECK (identity.has_role('investigator') AND identity.local_org(investigator_org_id)
                AND assignee_id = identity.actor_id() AND status IN ('pending_review', 'in_progress'));

CREATE POLICY history_investigator_append ON work.task_history FOR INSERT WITH CHECK (
    actor_id = identity.actor_id() AND identity.has_role('investigator') AND EXISTS (
        SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()
          AND identity.local_org(t.investigator_org_id)
    )
);

CREATE POLICY assignment_billing_snapshot ON work.task_assignments FOR SELECT USING (
    identity.has_role('insurer_staff') AND EXISTS (
        SELECT 1 FROM work.tasks t WHERE t.id = task_id AND identity.local_org(t.insurer_id)
    )
);

ALTER TABLE reports.attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports.versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports.version_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports.reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing.normal_fees ENABLE ROW LEVEL SECURITY;

CREATE POLICY version_read ON reports.versions FOR SELECT USING (
    (identity.has_role('insurer_staff') AND identity.local_org(insurer_id))
    OR (identity.has_role('investigator') AND author_id = identity.actor_id()
       AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()))
);

CREATE POLICY version_append ON reports.versions FOR INSERT WITH CHECK (
    identity.has_role('investigator') AND author_id = identity.actor_id() AND EXISTS (
        SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()
          AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
    )
);

CREATE POLICY version_file_read ON reports.version_files FOR SELECT USING (
    EXISTS (SELECT 1 FROM reports.versions v WHERE v.id = version_id)
);

CREATE FUNCTION reports.can_link_attachment(attachment uuid, task uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM reports.attachments a JOIN work.tasks t ON t.id = a.task_id
        WHERE a.id = attachment AND t.id = task AND a.status = 'ready'
          AND a.uploaded_by = identity.actor_id() AND t.assignee_id = identity.actor_id()
          AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
          AND identity.has_role('investigator')
    );
$$;

CREATE POLICY version_file_append ON reports.version_files FOR INSERT WITH CHECK (
    identity.has_role('investigator')
    AND EXISTS (SELECT 1 FROM reports.versions v WHERE v.id = version_id AND v.author_id = identity.actor_id()
                AND v.created_at = now())
    AND reports.can_link_attachment(attachment_id, task_id)
);

CREATE POLICY attachment_read ON reports.attachments FOR SELECT USING (
    (identity.has_role('insurer_staff') AND identity.local_org(insurer_id)
        AND EXISTS (SELECT 1 FROM reports.version_files f WHERE f.attachment_id = id))
    OR (identity.has_role('investigator') AND uploaded_by = identity.actor_id()
       AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()))
);

CREATE POLICY review_read ON reports.reviews FOR SELECT USING (
    EXISTS (SELECT 1 FROM reports.versions v WHERE v.id = version_id)
);
CREATE POLICY review_create ON reports.reviews FOR INSERT WITH CHECK (
    identity.has_role('insurer_staff') AND identity.local_org(insurer_id) AND reviewer_id = identity.actor_id()
);
CREATE POLICY fee_create ON billing.normal_fees FOR INSERT WITH CHECK (
    identity.has_role('insurer_staff') AND identity.local_org(insurer_id)
    AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.status = 'completed')
);

GRANT SELECT ON reports.attachments TO investigation_runtime;
GRANT SELECT, INSERT ON reports.versions, reports.version_files, reports.reviews TO investigation_runtime;
GRANT INSERT ON billing.normal_fees TO investigation_runtime;

CREATE FUNCTION reports.next_version(task uuid) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT coalesce(max(v.version_no), 0) + 1
    FROM work.tasks t LEFT JOIN reports.versions v ON v.task_id = t.id
    WHERE t.id = task AND identity.has_role('investigator') AND identity.local_org(t.investigator_org_id)
      AND t.assignee_id = identity.actor_id() AND t.status = 'in_progress'
    GROUP BY t.id;
$$;
REVOKE ALL ON FUNCTION reports.next_version(uuid), reports.can_link_attachment(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reports.next_version(uuid), reports.can_link_attachment(uuid, uuid) TO investigation_runtime;
