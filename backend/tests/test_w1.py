import os
import secrets
import time
from uuid import uuid4

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from app.db import execute, many, one, set_actor
from app.identity.auth import PASSWORDS, SESSION_COOKIE, digest, valid_totp_step
from app.main import create_app


def api_client(app):
    return TestClient(app, base_url=app.state.origin, client=(f"{uuid4().hex}.invalid", 50000))


@pytest.fixture(scope="module")
def installation():
    runtime_url = make_url(os.environ["DATABASE_URL"])
    migration_url = make_url(os.environ["MIGRATION_DATABASE_URL"])
    assert runtime_url.database.endswith("_test")
    assert (runtime_url.host, runtime_url.port, runtime_url.database) == (
        migration_url.host, migration_url.port, migration_url.database,
    )
    app = create_app()
    runtime = create_engine(runtime_url, pool_size=1, max_overflow=0, hide_parameters=True)
    owner = create_engine(migration_url, hide_parameters=True)
    actors = {}
    organizations = {}
    pairs = []
    suffix = uuid4().hex[:10]

    with owner.begin() as db:
        for key, kind in (
            ("platform", "platform"), ("insurer-a", "insurer"), ("insurer-b", "insurer"),
            ("team-a", "investigator"), ("team-b", "investigator"),
        ):
            if kind == "platform":
                org = one(db, "SELECT id FROM identity.organizations WHERE kind = 'platform'")
            else:
                org = None
            organizations[key] = org or one(
                db, "INSERT INTO identity.organizations (kind, name) VALUES (:kind, :name) RETURNING id",
                kind=kind, name=key + "-" + suffix,
            )

        for key, org, kind, role in (
            ("admin", "platform", "platform", "platform_admin"),
            ("audit", "platform", "platform", "security_auditor"),
            ("insurer-a", "insurer-a", "insurer", "insurer_staff"),
            ("insurer-b", "insurer-b", "insurer", "insurer_staff"),
            ("lead-a", "team-a", "investigator", "supervisor"),
            ("field-a", "team-a", "investigator", "investigator"),
            ("field-b", "team-b", "investigator", "investigator"),
        ):
            user = one(db, """INSERT INTO identity.users (organization_id, organization_kind, login)
                           VALUES (:org, :kind, :login) RETURNING id, organization_id, organization_kind, login""",
                       org=organizations[org]["id"], kind=kind, login=key + "-" + suffix)
            execute(db, """INSERT INTO identity.user_roles (user_id, organization_id, organization_kind, role)
                           VALUES (:id, :org, :kind, :role)""",
                    id=user["id"], org=user["organization_id"], kind=kind, role=role)
            password = secrets.token_urlsafe(20)
            seed = pyotp.random_base32() if role in {"platform_admin", "security_auditor", "supervisor"} else None
            execute(db, """INSERT INTO auth.credentials (user_id, password_hash, totp_seed_ciphertext)
                           VALUES (:id, :digest, :seed)""",
                    id=user["id"], digest=PASSWORDS.hash(password),
                    seed=app.state.cipher.encrypt(seed.encode()) if seed else None)
            actors[key] = {**user, "roles": [role], "password": password, "seed": seed}

        for insurer, team, active in (
            ("insurer-a", "team-a", True), ("insurer-a", "team-b", True),
            ("insurer-b", "team-b", True), ("insurer-b", "team-a", False),
        ):
            pairs.append(one(db, """INSERT INTO identity.partnerships (insurer_id, investigator_id, active)
                                   VALUES (:insurer, :team, :active) RETURNING id, insurer_id, investigator_id""",
                             insurer=organizations[insurer]["id"], team=organizations[team]["id"], active=active))

    yield app, owner, runtime, actors, organizations, pairs
    app.state.engine.dispose()
    owner.dispose()
    runtime.dispose()


@pytest.fixture(scope="module")
def clients(installation):
    app, _, _, actors, _, _ = installation
    sessions = {}
    for key, actor in actors.items():
        client = api_client(app)
        payload = {"login": actor["login"], "password": actor["password"]}
        headers = csrf(client, app.state.origin)
        assert client.get("/api/auth/me").status_code == 401
        if actor["seed"]:
            challenge = client.post("/api/auth/login", json=payload, headers=headers)
            assert challenge.status_code == 401 and challenge.json()["detail"]["code"] == "mfa_required"
            assert client.get("/api/auth/me").status_code == 401
            payload["otp"] = pyotp.TOTP(actor["seed"]).now()
        accepted = client.post("/api/auth/login", json=payload, headers=headers)
        assert accepted.status_code == 200
        assert all(flag in accepted.headers["set-cookie"] for flag in ("Secure", "HttpOnly", "SameSite=lax"))
        assert client.get("/api/auth/me").status_code == 200
        sessions[key] = client
    yield sessions
    for client in sessions.values():
        client.close()


def csrf(client, origin):
    return {"Origin": origin, "X-CSRF-Token": client.get("/api/auth/csrf").json()["token"]}


def test_real_database_restricted_rls_and_pool(installation):
    _, owner, runtime, actors, orgs, pairs = installation
    all_org_ids = {row["id"] for row in orgs.values()}
    with runtime.begin() as db:
        attrs = one(db, """SELECT rolname, rolsuper, rolbypassrls, rolcreaterole,
                          pg_has_role(current_user, 'investigation_migrate', 'MEMBER') AS inherits_migration
                          FROM pg_roles WHERE rolname = current_user""")
        assert attrs == dict(rolname="investigation_runtime", rolsuper=False, rolbypassrls=False,
                             rolcreaterole=False, inherits_migration=False)
        tables = many(db, """SELECT relrowsecurity, pg_get_userbyid(relowner) AS owner
                          FROM pg_class WHERE oid IN ('identity.organizations'::regclass,
                          'identity.users'::regclass, 'identity.user_roles'::regclass,
                          'identity.partnerships'::regclass, 'identity.audit_events'::regclass)""")
        assert len(tables) == 5 and all(row == {"relrowsecurity": True, "owner": "investigation_migrate"} for row in tables)
        pid = execute(db, "SELECT pg_backend_pid()").scalar_one()
        assert many(db, "SELECT id FROM identity.organizations") == []
        set_actor(db, actors["insurer-a"])
        assert [row["id"] for row in many(db, "SELECT id FROM identity.organizations")] == [orgs["insurer-a"]["id"]]
        assert {row["id"] for row in many(db, "SELECT id FROM identity.partnerships")} == {pairs[0]["id"], pairs[1]["id"]}

    with runtime.connect() as db:
        assert execute(db, "SELECT pg_backend_pid()").scalar_one() == pid
        assert many(db, "SELECT id FROM identity.organizations") == []
        set_actor(db, actors["insurer-b"])
        assert [row["id"] for row in many(db, "SELECT id FROM identity.partnerships")] == [pairs[2]["id"]]
        db.rollback()

    with runtime.begin() as db:
        assert execute(db, "SELECT pg_backend_pid()").scalar_one() == pid
        assert many(db, "SELECT id FROM identity.organizations") == []
        set_actor(db, actors["lead-a"])
        assert execute(db, "UPDATE identity.users SET active = false WHERE id = :id",
                       id=actors["field-b"]["id"]).rowcount == 0
        with pytest.raises(DBAPIError) as rejected, db.begin_nested():
            execute(db, """INSERT INTO identity.users (organization_id, organization_kind, login)
                           VALUES (:org, 'investigator', :login)""",
                    org=orgs["team-b"]["id"], login="forbidden-" + uuid4().hex)
        assert rejected.value.orig.sqlstate == "42501"
        with pytest.raises(DBAPIError) as rejected, db.begin_nested():
            execute(db, "UPDATE identity.users SET organization_id = :org WHERE id = :id",
                    org=orgs["team-b"]["id"], id=actors["field-a"]["id"])
        assert rejected.value.orig.sqlstate == "42501"
        with pytest.raises(DBAPIError) as rejected, db.begin_nested():
            execute(db, "SELECT password_hash FROM auth.credentials")
        assert rejected.value.orig.sqlstate == "42501"
        with pytest.raises(DBAPIError) as rejected, db.begin_nested():
            execute(db, "DELETE FROM identity.audit_events")
        assert rejected.value.orig.sqlstate == "42501"

    with runtime.begin() as db:
        set_actor(db, actors["admin"])
        assert all_org_ids <= {row["id"] for row in many(db, "SELECT id FROM identity.organizations")}
    with owner.begin() as db:
        assert one(db, "SELECT active, organization_id FROM identity.users WHERE id = :id",
                   id=actors["field-b"]["id"]) == {"active": True, "organization_id": orgs["team-b"]["id"]}


def test_api_cross_scope(installation, clients):
    app, _, _, actors, orgs, pairs = installation
    a = clients["insurer-a"]
    b = clients["insurer-b"]
    supervisor = clients["lead-a"]
    assert {item["id"] for item in a.get("/api/identity/partnerships").json()} == {str(pairs[0]["id"]), str(pairs[1]["id"])}
    assert [item["id"] for item in b.get("/api/identity/partnerships").json()] == [str(pairs[2]["id"])]
    assert b.get(f"/api/identity/organizations/{orgs['insurer-a']['id']}").status_code == 404
    assert a.get("/api/identity/users").status_code == 403
    assert {item["id"] for item in supervisor.get("/api/identity/users").json()} == {
        str(actors["field-a"]["id"]), str(actors["lead-a"]["id"]),
    }
    response = supervisor.patch(f"/api/identity/users/{actors['field-b']['id']}",
                                headers=csrf(supervisor, app.state.origin), json={"active": False})
    assert response.status_code == 404

    response = supervisor.post("/api/identity/users", headers=csrf(supervisor, app.state.origin),
                               json={"organization_id": str(orgs["team-b"]["id"]), "roles": ["investigator"],
                                     "login": "forbidden-" + uuid4().hex, "password": secrets.token_urlsafe(20)})
    assert response.status_code == 403
    assert clients["admin"].get("/api/identity/audit").status_code == 403
    events = clients["audit"].get("/api/identity/audit").json()
    denied = next(item for item in events if item["request_id"] == response.headers["X-Request-ID"])
    assert denied["result"] == "denied"
    assert denied["organization_id"] == str(orgs["team-a"]["id"])


def test_manage_revoke_and_fail_closed(installation, clients):
    app, owner, _, actors, orgs, _ = installation
    admin = clients["admin"]
    path = "/api/identity/users"
    target = {"organization_id": str(orgs["team-a"]["id"]),
              "login": "field-" + uuid4().hex, "password": secrets.token_urlsafe(20), "roles": ["investigator"]}
    headers = csrf(admin, app.state.origin)
    assert admin.post(path, json=target, headers={**headers, "Origin": "https://unrelated.invalid"}).status_code == 403
    assert admin.post(path, json=target).status_code == 403

    with owner.begin() as db:
        execute(db, "REVOKE INSERT ON identity.audit_events FROM investigation_runtime")
    try:
        rejected = admin.post(path, json=target, headers=headers)
        assert rejected.status_code == 503
        with owner.begin() as db:
            assert one(db, "SELECT id FROM identity.users WHERE login = :login", login=target["login"]) is None
    finally:
        with owner.begin() as db:
            execute(db, "GRANT INSERT ON identity.audit_events TO investigation_runtime")

    created = admin.post(path, json=target, headers=headers)
    assert created.status_code == 201
    user_id = created.json()["id"]
    events = clients["audit"].get("/api/identity/audit").json()
    assert any(event["action"] == "user.create" and event["resource_id"] == user_id
               and event["request_id"] == created.headers["X-Request-ID"] for event in events)
    own_role = admin.put(f"{path}/{actors['admin']['id']}/roles",
                         json={"roles": ["finance"]}, headers=headers)
    assert own_role.status_code == 403
    assert any(e["request_id"] == own_role.headers["X-Request-ID"] and e["result"] == "denied"
               for e in clients["audit"].get("/api/identity/audit").json())

    with api_client(app) as client:
        credentials = {key: target[key] for key in ("login", "password")}
        login_headers = csrf(client, app.state.origin)
        assert client.post("/api/auth/login", json=credentials, headers=login_headers).status_code == 200
        change = admin.put(f"{path}/{user_id}/roles", json={"roles": ["finance"]}, headers=headers)
        assert change.status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert client.post("/api/auth/login", json=credentials, headers=login_headers).json()["roles"] == ["finance"]
        token_hash = digest(client.cookies[SESSION_COOKIE])
        assert admin.patch(f"{path}/{user_id}", json={"active": False}, headers=headers).status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        with owner.begin() as db:
            assert one(db, "SELECT active FROM identity.users WHERE id = :id", id=user_id)["active"] is False
            assert one(db, "SELECT user_id FROM auth.sessions WHERE token_hash = :hash", hash=token_hash) is None
            assert one(db, "SELECT action FROM identity.audit_events WHERE resource_id = :id AND action = 'user.status'",
                       id=user_id)["action"] == "user.status"


def test_login_rate_limit_and_totp_replay(installation, clients):
    app, owner, _, actors, _, _ = installation
    with api_client(app) as client:
        headers = csrf(client, app.state.origin)
        unknown = {"login": "missing-" + uuid4().hex, "password": secrets.token_urlsafe(20)}
        for _ in range(8):
            assert client.post("/api/auth/login", json=unknown, headers=headers).status_code == 401
        response = client.post("/api/auth/login", json=unknown, headers=headers)
        assert response.status_code == 429 and response.headers["Retry-After"] == "300"

        actor = actors["audit"]
        with owner.begin() as db:
            step = one(db, "SELECT last_totp_step FROM auth.credentials WHERE user_id = :id",
                       id=actor["id"])["last_totp_step"]
        code = pyotp.TOTP(actor["seed"]).at(step * 30)
        response = client.post("/api/auth/login", headers=headers,
                               json={"login": actor["login"], "password": actor["password"], "otp": code})
        assert response.status_code == 401


def test_organizations_and_partnership_lifecycle(installation, clients):
    app, owner, _, actors, orgs, _ = installation
    admin = clients["admin"]
    headers = csrf(admin, app.state.origin)
    response = admin.post("/api/identity/organizations", headers=headers,
                          json={"kind": "insurer", "name": "虚构机构-" + uuid4().hex})
    assert response.status_code == 201
    insurer_id = response.json()["id"]
    pair_body = {"insurer_id": insurer_id, "investigator_id": str(orgs["team-a"]["id"])}
    created = admin.post("/api/identity/partnerships", json=pair_body, headers=headers)
    assert created.status_code == 201
    assert admin.post("/api/identity/partnerships", json=pair_body, headers=headers).status_code == 409
    pair_id = created.json()["id"]
    assert admin.patch(f"/api/identity/partnerships/{pair_id}", json={"active": False},
                       headers=headers).json()["active"] is False
    assert admin.patch(f"/api/identity/organizations/{insurer_id}", json={"active": False},
                       headers=headers).json()["active"] is False
    assert admin.patch(f"/api/identity/partnerships/{pair_id}", json={"active": True}, headers=headers).status_code == 404
    with owner.begin() as db:
        assert one(db, "SELECT active FROM identity.partnerships WHERE id = :id", id=pair_id)["active"] is False
        assert one(db, "SELECT active FROM identity.organizations WHERE id = :id", id=insurer_id)["active"] is False

    with api_client(app) as client:
        credentials = {key: actors["insurer-b"][key] for key in ("login", "password")}
        response = client.post("/api/auth/login", json={**credentials, "entry": "h5"},
                               headers=csrf(client, app.state.origin))
        assert response.status_code == 403
        assert client.get("/api/auth/me").status_code == 401


def test_totp_window_and_encrypted_seed(installation, monkeypatch):
    app, _, _, actors, _, _ = installation
    seed = actors["admin"]["seed"]
    ciphertext = app.state.cipher.encrypt(seed.encode())
    assert seed.encode() not in ciphertext
    timestamp = 1_800_000_000
    monkeypatch.setattr(time, "time", lambda: timestamp)
    totp = pyotp.TOTP(seed)
    assert valid_totp_step(app.state.cipher, ciphertext, totp.at(timestamp)) == timestamp // 30
    assert valid_totp_step(app.state.cipher, ciphertext, totp.at(timestamp - 60)) is None
