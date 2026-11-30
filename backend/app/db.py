from sqlalchemy import Connection, text


def execute(db: Connection, sql: str, **params):
    return db.execute(text(sql), params)


def one(db: Connection, sql: str, **params):
    item = execute(db, sql, **params).mappings().one_or_none()
    return dict(item) if item is not None else None


def many(db: Connection, sql: str, **params):
    return [dict(item) for item in execute(db, sql, **params).mappings()]


def set_actor(db: Connection, actor: dict):
    execute(
        db,
        """SELECT set_config('identity.actor_id', :actor, true),
                  set_config('identity.organization_id', :organization, true),
                  set_config('identity.roles', :roles, true)""",
        actor=str(actor["id"]),
        organization=str(actor["organization_id"]),
        roles=",".join(actor["roles"]),
    )
