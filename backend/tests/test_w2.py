from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.db import execute, many, one, set_actor
from app.security.fields import CryptographyUnavailable, DataKey, FieldCrypto
from test_w1 import api_client, clients, csrf, installation


class TestKeyProvider:
    """Process-only keyring for tests. No deployment path can select this provider."""

    __test__ = False

    def __init__(self):
        self.wrapped = {}

    def generate(self, scope, context):
        reference = uuid4().hex
        key = DataKey(AESGCM.generate_key(bit_length=256), reference, str(scope), "test-generation")
        self.wrapped[reference] = (scope, context, key)
        return key

    def unwrap(self, scope, context, wrapped, key_id, version):
        expected_scope, expected_context, key = self.wrapped[wrapped]
        if (scope, context, key_id, version) != (expected_scope, expected_context, key.key_id, key.key_version):
            raise CryptographyUnavailable()
        return key.plaintext


def send(client, app, method, path, body):
    return client.request(method, path, json=body, headers=csrf(client, app.state.origin))


def test_field_binding_and_tamper():
    scope, record, foreign = uuid4(), uuid4(), uuid4()
    crypto = FieldCrypto(TestKeyProvider())
    sealed = crypto.seal(scope, record, "task", {"contact": "虚构联系方式", "instructions": "虚构调查说明"})
    assert crypto.open(scope, record, "task", sealed, ("contact",)) == {"contact": "虚构联系方式"}
    assert "虚构联系方式" not in str(sealed)
    with pytest.raises(CryptographyUnavailable):
        crypto.open(foreign, record, "task", sealed, ("contact",))
    with pytest.raises(CryptographyUnavailable):
        crypto.open(scope, uuid4(), "task", sealed, ("contact",))
    with pytest.raises(CryptographyUnavailable):
        crypto.open(scope, record, "injury", sealed, ("contact",))
    missing = {**sealed, "fields": {"instructions": sealed["fields"]["instructions"]}}
    with pytest.raises(CryptographyUnavailable):
        crypto.open(scope, record, "task", missing, ("contact",))
    sealed["fields"]["contact"] = sealed["fields"]["instructions"]
    with pytest.raises(CryptographyUnavailable):
        crypto.open(scope, record, "task", sealed, ("contact",))


def test_w2_business_flow_with_test_provider(installation, clients, monkeypatch):
    app, owner, runtime, actors, orgs, _ = installation
    root = clients["admin"]
    a = clients["insurer-a"]
    b = clients["insurer-b"]
    lead = clients["lead-a"]
    field_a = clients["field-a"]
    tail = uuid4().hex[:10]
    work = "/api/work"

    hospital_response = send(root, app, "POST", work + "/hospitals", {"name": "虚构医院-" + tail})
    assert hospital_response.status_code == 201
    hospital = hospital_response.json()["id"]
    assert send(a, app, "POST", work + "/hospitals", {"name": "虚构未授权医院"}).status_code == 403
    case_payload = {"case_number": "DEMO-" + tail}
    created = send(a, app, "POST", work + "/cases", case_payload)
    assert created.status_code == 201
    case = created.json()["id"]
    assert send(a, app, "POST", work + "/cases", case_payload).status_code == 409
    assert send(b, app, "POST", work + "/cases", case_payload).status_code == 201
    assert b.get(f"{work}/cases/{case}/injured").status_code == 404

    injury_input = {"name": "虚构伤员甲", "phone": "虚构号码", "hospital_id": hospital, "notes": "虚构病情说明"}
    assert app.state.fields is None
    assert send(a, app, "POST", f"{work}/cases/{case}/injured", injury_input).status_code == 503
    with owner.begin() as db:
        assert one(db, "SELECT count(*) AS n FROM work.injured WHERE case_id = :id", id=case)["n"] == 0
    monkeypatch.setattr(app.state, "fields", FieldCrypto(TestKeyProvider()))
    created = send(a, app, "POST", f"{work}/cases/{case}/injured", injury_input)
    assert created.status_code == 201
    injured = created.json()["id"]
    assert a.get(f"{work}/injured/{injured}").json()["phone"] == injury_input["phone"]
    assert b.get(f"{work}/injured/{injured}").status_code == 404
    assert lead.get(f"{work}/injured/{injured}").status_code == 403

    # Assign a second user in the same test team so transfer changes the active row authorization.
    new_password = token_urlsafe(23)
    new_login = "transfer-" + tail
    response = send(root, app, "POST", "/api/identity/users", {
        "organization_id": str(orgs["team-a"]["id"]), "roles": ["investigator"],
        "login": new_login, "password": new_password,
    })
    assert response.status_code == 201
    transferred_to = response.json()["id"]
    assert send(lead, app, "PUT", f"{work}/investigators/{actors['field-a']['id']}/coverage",
                {"hospital_ids": [hospital]}).status_code == 200
    roster = lead.get(f"{work}/investigators", params={"hospital_id": hospital})
    assert roster.status_code == 200
    assert roster.json()[0]["id"] == str(actors["field-a"]["id"])
    assert {item["id"] for item in roster.json()} == {str(actors["field-a"]["id"]), transferred_to}
    assert send(lead, app, "PUT", f"{work}/investigators/{actors['field-b']['id']}/coverage",
                {"hospital_ids": [hospital]}).status_code == 409

    payload = {"case_id": case, "injured_id": injured, "hospital_id": hospital,
               "investigator_org_id": str(orgs["team-a"]["id"]),
               "task_type": "initial", "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
               "instructions": "虚构取证要求", "contact": "虚构联系方式", "notes": "仅保险侧可读的虚构备注"}
    assert send(b, app, "POST", work + "/tasks", payload).status_code == 404
    created = send(a, app, "POST", work + "/tasks", payload)
    assert created.status_code == 201
    task_id = created.json()["id"]
    task = f"{work}/tasks/{task_id}"
    payload["instructions"] = "虚构修改后的取证要求"
    assert send(a, app, "PUT", task, payload).status_code == 200
    assert a.get(task).json()["instructions"] == payload["instructions"]
    assert lead.get(task).status_code == 404
    assert send(a, app, "POST", task + "/publish", {}).status_code == 409

    with owner.begin() as db:
        for org, kind, price in (("insurer-a", "insurer", 8500), ("team-a", "investigator", 4700)):
            execute(db, """INSERT INTO work.organization_prices (organization_id, organization_kind, task_type, cents)
                           VALUES (:org, :kind, 'initial', :price)""",
                    org=orgs[org]["id"], kind=kind, price=price)
        for user, reward in ((actors["field-a"]["id"], 1800), (transferred_to, 2100)):
            execute(db, """INSERT INTO work.investigator_rates (organization_id, investigator_id, task_type, cents)
                           VALUES (:org, :user, 'initial', :reward)""",
                    org=orgs["team-a"]["id"], user=user, reward=reward)
        assert one(db, "SELECT published_at, status FROM work.tasks WHERE id = :id",
                   id=task_id) == {"published_at": None, "status": "draft"}
        assert "虚构伤员甲" not in str(one(db, "SELECT sealed_fields FROM work.injured WHERE id = :id", id=injured))
        assert "虚构取证要求" not in str(one(db, "SELECT sealed_fields FROM work.tasks WHERE id = :id", id=task_id))

    headers = csrf(a, app.state.origin)

    def publish_once():
        with TestClient(app, base_url=app.state.origin, cookies=dict(a.cookies)) as client:
            return client.post(task + "/publish", headers=headers, json={})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: publish_once(), range(2)))
    assert [response.status_code for response in results] == [200, 200]
    assert all(response.json()["status"] == "pending_dispatch" for response in results)
    assert send(a, app, "PUT", task, payload).status_code == 409
    duplicate = send(a, app, "POST", work + "/tasks", payload).json()["id"]
    duplicate_path = f"{work}/tasks/{duplicate}/publish"
    rejected = send(a, app, "POST", duplicate_path, {})
    assert rejected.status_code == 409 and rejected.json()["detail"]["code"] == "duplicate_task"
    assert send(a, app, "POST", duplicate_path, {"confirm_duplicate": True}).status_code == 200

    assert b.get(task).status_code == 404
    supervisor_view = lead.get(task)
    assert supervisor_view.status_code == 200
    # 主管派单前可读调查要求；联系方式与保险内部备注仍不开放。
    assert supervisor_view.json()["instructions"] == payload["instructions"]
    assert not {"contact", "department", "notes"} & supervisor_view.json().keys()
    assert "hospital_id" not in root.get(task).json()
    assert send(lead, app, "POST", task + "/assign", {"investigator_id": str(actors["field-b"]["id"])}).status_code == 409
    assert send(lead, app, "POST", task + "/assign", {"investigator_id": str(actors["field-a"]["id"])}).status_code == 200
    assert field_a.get(task).json()["injured_contact"] == {"name": injury_input["name"], "phone": injury_input["phone"]}
    assert "notes" not in field_a.get(task).json()

    with owner.begin() as db:
        execute(db, "UPDATE work.organization_prices SET cents = 9900 WHERE organization_id = :org",
                org=orgs["insurer-a"]["id"])
        execute(db, "UPDATE work.investigator_rates SET cents = 3000 WHERE investigator_id = :id",
                id=actors["field-a"]["id"])

    assert send(lead, app, "POST", task + "/assign", {"investigator_id": transferred_to}).status_code == 200
    assert field_a.get(task).status_code == 404
    with runtime.begin() as db:
        set_actor(db, actors["field-a"])
        assert one(db, "SELECT id FROM work.tasks WHERE id = :id", id=task_id) is None
        assert many(db, "SELECT * FROM work.assigned_contact(:id)", id=task_id) == []

    with api_client(app) as new_field:
        assert send(new_field, app, "POST", "/api/auth/login",
                    {"login": new_login, "password": new_password, "entry": "h5"}).status_code == 200
        assert new_field.get(task).json()["instructions"] == payload["instructions"]
        stopped = send(a, app, "POST", task + "/cancel", {"reason": "虚构取消原因"})
        assert stopped.status_code == 200 and stopped.json()["status"] == "cancelled"
        assert new_field.get(task).status_code == 404
        assert a.get(task).json()["reason"] == "虚构取消原因"
        assert send(lead, app, "POST", task + "/assign", {"investigator_id": transferred_to}).status_code in {404, 409}

    with owner.begin() as db:
        terminal = one(db, """SELECT status, insurance_cents, service_cents, assignee_id::text AS assignee_id
                             FROM work.tasks WHERE id = :id""", id=task_id)
        assert terminal == {"status": "cancelled", "insurance_cents": 8500,
                            "service_cents": 4700, "assignee_id": transferred_to}
        assert [item["reward_cents"] for item in many(db, """SELECT reward_cents FROM work.task_assignments
                   WHERE task_id = :id ORDER BY ordinal""", id=task_id)] == [1800, 2100]
        assert [item["action"] for item in many(db, """SELECT action FROM work.task_history
                   WHERE task_id = :id ORDER BY created_at, id""", id=task_id)] == [
                       "create", "edit", "publish", "assign", "reassign", "cancel",
                   ]
