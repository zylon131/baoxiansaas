import json
from uuid import UUID

from sqlalchemy import Connection

from app.db import execute


def audit(
    db: Connection, actor: dict, request_id: UUID, action: str,
    resource: UUID, *, organization: UUID | None = None,
    result: str = "success", details: dict | None = None,
):
    execute(
        db,
        """INSERT INTO identity.audit_events
           (actor_id, organization_id, resource_id, action, result, request_id, details)
           VALUES (:actor, :org, :resource, :action, :result, :request, CAST(:details AS jsonb))""",
        actor=actor["id"], org=organization or actor["organization_id"],
        resource=resource, action=action, result=result, request=request_id,
        details=json.dumps(details or {}),
    )
