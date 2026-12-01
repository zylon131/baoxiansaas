ALTER TABLE reports.attachments
    ADD COLUMN envelope jsonb CHECK (jsonb_typeof(envelope) = 'object'),
    ADD COLUMN page_count integer NOT NULL DEFAULT 0 CHECK (page_count BETWEEN 0 AND 80),
    ADD COLUMN failure text CHECK (failure IN ('invalid', 'interrupted', 'processing')),
    ADD COLUMN discarded boolean NOT NULL DEFAULT false;

CREATE TABLE reports.file_jobs (
    attachment_id uuid PRIMARY KEY REFERENCES reports.attachments (id),
    phase text NOT NULL CHECK (phase IN ('staging', 'scan', 'cleanup')),
    due_at timestamptz NOT NULL,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0)
);
CREATE INDEX report_file_jobs_due ON reports.file_jobs (due_at, attachment_id);

CREATE TABLE reports.drafts (
    task_id uuid NOT NULL,
    insurer_id uuid NOT NULL,
    author_id uuid NOT NULL REFERENCES identity.users (id),
    outcome text NOT NULL CHECK (outcome IN ('all', 'partial', 'unavailable')),
    sealed_fields jsonb NOT NULL CHECK (jsonb_typeof(sealed_fields) = 'object'),
    PRIMARY KEY (task_id, author_id),
    FOREIGN KEY (task_id, insurer_id) REFERENCES work.tasks (id, insurer_id)
);

CREATE TABLE reports.download_grants (
    task_id uuid NOT NULL REFERENCES work.tasks (id),
    user_id uuid NOT NULL REFERENCES identity.users (id),
    PRIMARY KEY (task_id, user_id)
);

ALTER TABLE reports.file_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports.drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports.download_grants ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, UPDATE, DELETE ON reports.drafts TO investigation_runtime;
GRANT INSERT ON reports.attachments TO investigation_runtime;

CREATE POLICY draft_owner ON reports.drafts USING (
    author_id = identity.actor_id() AND identity.has_role('investigator') AND EXISTS (
        SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()
          AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
    )
);
CREATE POLICY attachment_insert ON reports.attachments FOR INSERT WITH CHECK (
    uploaded_by = identity.actor_id() AND identity.has_role('investigator') AND status = 'pending'
    AND NOT discarded AND page_count = 0 AND envelope IS NOT NULL AND EXISTS (
        SELECT 1 FROM work.tasks t WHERE t.id = task_id AND t.assignee_id = identity.actor_id()
          AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
    )
);
CREATE OR REPLACE FUNCTION reports.can_link_attachment(attachment uuid, task uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM reports.attachments a JOIN work.tasks t ON t.id = a.task_id
        WHERE a.id = attachment AND t.id = task AND a.status = 'ready' AND NOT a.discarded
          AND a.uploaded_by = identity.actor_id() AND t.assignee_id = identity.actor_id()
          AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
          AND identity.has_role('investigator')
    );
$$;

CREATE FUNCTION reports.stage_file(file uuid) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    INSERT INTO reports.file_jobs (attachment_id, phase, due_at)
    SELECT a.id, 'staging', now() + interval '10 minutes' FROM reports.attachments a
    JOIN work.tasks t ON t.id = a.task_id
    WHERE a.id = file AND a.uploaded_by = identity.actor_id() AND t.assignee_id = identity.actor_id()
      AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
      AND identity.has_role('investigator') AND a.status = 'pending' AND NOT a.discarded
    ON CONFLICT (attachment_id) DO NOTHING RETURNING true;
$$;

CREATE FUNCTION reports.queue_file(file uuid) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    UPDATE reports.file_jobs j SET phase = 'scan', due_at = now()
    FROM reports.attachments a JOIN work.tasks t ON t.id = a.task_id
    WHERE j.attachment_id = file AND a.id = file AND j.phase = 'staging'
      AND a.uploaded_by = identity.actor_id() AND t.assignee_id = identity.actor_id()
      AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
      AND identity.has_role('investigator') AND a.status = 'pending' AND NOT a.discarded
    RETURNING true;
$$;

CREATE FUNCTION reports.claim_file() RETURNS TABLE (
    id uuid, insurer_id uuid, object_id text, media_type text, byte_size bigint,
    content_sha256 text, envelope jsonb, phase text, attempts integer
)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT a.id, a.insurer_id, a.object_id, a.media_type, a.byte_size, a.content_sha256,
           a.envelope, j.phase, j.attempts
    FROM reports.file_jobs j JOIN reports.attachments a ON a.id = j.attachment_id
    WHERE identity.actor_id() IS NULL AND j.due_at <= now()
    ORDER BY j.due_at, j.attachment_id LIMIT 1 FOR UPDATE OF j SKIP LOCKED;
$$;

CREATE FUNCTION reports.finish_file(file uuid, pages integer, problem text, retry boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE job record;
BEGIN
    IF identity.actor_id() IS NOT NULL THEN
        RAISE EXCEPTION 'file processing requires a background context';
    END IF;
    SELECT * INTO STRICT job FROM reports.file_jobs WHERE attachment_id = file FOR UPDATE;
    IF retry AND (job.phase = 'cleanup' OR job.attempts < 2) THEN
        UPDATE reports.file_jobs SET attempts = attempts + 1,
            due_at = now() + make_interval(secs => 10 * power(2, least(attempts, 6)))
        WHERE attachment_id = file;
    ELSIF job.phase = 'cleanup' THEN
        DELETE FROM reports.file_jobs WHERE attachment_id = file;
    ELSIF pages > 0 AND job.phase = 'scan' AND problem IS NULL THEN
        UPDATE reports.attachments SET status = 'ready', page_count = pages WHERE id = file;
        DELETE FROM reports.file_jobs WHERE attachment_id = file;
    ELSE
        UPDATE reports.attachments SET status = 'failed', failure = problem WHERE id = file;
        UPDATE reports.file_jobs SET phase = 'cleanup', attempts = 0, due_at = now() WHERE attachment_id = file;
    END IF;
END;
$$;

CREATE FUNCTION reports.discard_file(file uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM reports.attachments a JOIN work.tasks t ON t.id = a.task_id
        WHERE a.id = file AND a.uploaded_by = identity.actor_id() AND t.assignee_id = identity.actor_id()
          AND t.status = 'in_progress' AND identity.local_org(t.investigator_org_id)
          AND identity.has_role('investigator') AND NOT a.discarded
          AND NOT EXISTS (SELECT 1 FROM reports.version_files v WHERE v.attachment_id = a.id)
    ) THEN
        RETURN false;
    END IF;
    INSERT INTO reports.file_jobs (attachment_id, phase, due_at) VALUES (file, 'cleanup', now())
    ON CONFLICT (attachment_id) DO UPDATE SET phase = 'cleanup', attempts = 0, due_at = now();
    UPDATE reports.attachments SET discarded = true WHERE id = file;
    RETURN true;
END;
$$;

CREATE FUNCTION reports.can_download(task uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT identity.has_role('insurer_staff') AND EXISTS (
        SELECT 1 FROM reports.download_grants g JOIN work.tasks t ON t.id = g.task_id
        WHERE t.id = task AND g.user_id = identity.actor_id() AND identity.local_org(t.insurer_id)
    );
$$;

CREATE FUNCTION reports.change_download(task uuid, recipient uuid, enabled boolean) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT identity.has_role('platform_admin') OR identity.actor_id() = recipient OR NOT EXISTS (
        SELECT 1 FROM work.tasks t JOIN identity.users u ON u.organization_id = t.insurer_id
        WHERE t.id = task AND u.id = recipient AND (NOT enabled OR (u.active AND EXISTS (
            SELECT 1 FROM identity.user_roles ur WHERE ur.user_id = u.id AND ur.role = 'insurer_staff'
        )))
    ) THEN
        RETURN false;
    END IF;
    IF enabled THEN
        INSERT INTO reports.download_grants (task_id, user_id) VALUES (task, recipient) ON CONFLICT DO NOTHING;
    ELSE
        DELETE FROM reports.download_grants WHERE task_id = task AND user_id = recipient;
    END IF;
    RETURN true;
END;
$$;

CREATE FUNCTION reports.download_candidates(task uuid) RETURNS TABLE (id uuid, login text, granted boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT u.id, u.login, g.user_id IS NOT NULL
    FROM work.tasks t JOIN identity.users u ON u.organization_id = t.insurer_id
    LEFT JOIN reports.download_grants g ON g.task_id = t.id AND g.user_id = u.id
    WHERE t.id = task AND identity.has_role('platform_admin') AND (
        g.user_id IS NOT NULL OR (u.active AND EXISTS (
            SELECT 1 FROM identity.user_roles ur WHERE ur.user_id = u.id AND ur.role = 'insurer_staff'
        ))
    ) ORDER BY u.login;
$$;

REVOKE ALL ON FUNCTION reports.stage_file(uuid), reports.queue_file(uuid), reports.claim_file(),
    reports.finish_file(uuid, integer, text, boolean), reports.discard_file(uuid),
    reports.change_download(uuid, uuid, boolean), reports.can_download(uuid), reports.download_candidates(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reports.stage_file(uuid), reports.queue_file(uuid), reports.claim_file(),
    reports.finish_file(uuid, integer, text, boolean), reports.discard_file(uuid),
    reports.change_download(uuid, uuid, boolean), reports.can_download(uuid), reports.download_candidates(uuid)
    TO investigation_runtime;
