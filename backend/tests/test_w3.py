import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest

from app.db import execute, one
from app.security.fields import FieldCrypto
from test_w1 import api_client, clients, installation
from test_w2 import TestKeyProvider, send


def seeded_task(installation, *, file_status=None):
    app, owner, _, actors, orgs, _ = installation
    task, case, injury, hospital = [uuid4() for _ in range(4)]
    file_id = uuid4() if file_status else None
    insurer = orgs["insurer-a"]["id"]
    company = orgs["team-a"]["id"]
    worker = actors["field-a"]["id"]
    # 任务要求与伤员姓名按正式路径加密：主管读任务详情、列表带伤员姓名时都要能解开。
    crypto = app.state.fields
    sealed_task = json.dumps(crypto.seal(insurer, task, "task", {"instructions": "虚构取证要求", "contact": "虚构联系方式"})) if crypto else "{}"
    sealed_injury = json.dumps(crypto.seal(insurer, injury, "injury", {"name": "虚构伤员"})) if crypto else "{}"
    with owner.begin() as db:
        execute(db, "INSERT INTO work.hospitals (id, name) VALUES (:id, :name)", id=hospital, name="虚构医院-" + hospital.hex)
        execute(db, """INSERT INTO work.cases (id, insurer_id, owner_id, case_number)
                       VALUES (:id, :org, :owner, :number)""", id=case, org=insurer, owner=actors["insurer-a"]["id"], number=case.hex)
        execute(db, """INSERT INTO work.injured (id, case_id, insurer_id, hospital_id, sealed_fields)
                       VALUES (:id, :case, :org, :hospital, CAST(:sealed AS jsonb))""",
                id=injury, case=case, org=insurer, hospital=hospital, sealed=sealed_injury)
        execute(db, """INSERT INTO work.tasks (id, case_id, insurer_id, injured_id, hospital_id, investigator_org_id,
                           assignee_id, task_type, status, due_at, sealed_fields, insurance_cents, service_cents, published_at)
                       VALUES (:id, :case, :org, :injury, :hospital, :company, :worker, 'initial', 'in_progress',
                               now() + interval '1 day', CAST(:sealed AS jsonb), 12000, 7000, now())""",
                id=task, case=case, org=insurer, injury=injury, hospital=hospital, company=company, worker=worker,
                sealed=sealed_task)
        execute(db, """INSERT INTO work.task_assignments
                           (task_id, organization_id, ordinal, investigator_id, assigned_by, reward_cents)
                       VALUES (:task, :company, 1, :worker, :supervisor, 2100)""",
                task=task, company=company, worker=worker, supervisor=actors["lead-a"]["id"])
        if file_id:
            # Metadata fixture only. The W3 OSS and worker gates need separate real evidence.
            execute(db, """INSERT INTO reports.attachments
                               (id, task_id, insurer_id, uploaded_by, status, media_type, byte_size, object_id, content_sha256)
                           VALUES (:id, :task, :org, :worker, :status, 'application/pdf', 10, :object, :digest)""",
                    id=file_id, task=task, org=insurer, worker=worker, status=file_status, object=file_id.hex, digest="0" * 64)
    return task, str(file_id) if file_id else None


@pytest.fixture
def report_crypto(installation):
    app = installation[0]
    app.state.fields = FieldCrypto(TestKeyProvider())
    yield
    app.state.fields = None


def test_report_states_and_fee_transaction(installation, clients, report_crypto):
    app, owner, _, _, _, _ = installation
    insurer = clients["insurer-a"]
    worker = clients["field-a"]
    task, attachment = seeded_task(installation, file_status="pending")
    route = f"/api/reports/tasks/{task}"
    body = {"outcome": "partial", "description": "虚构调查说明", "attachment_ids": [attachment]}
    assert send(worker, app, "POST", route + "/submit", body).status_code == 409
    assert send(worker, app, "POST", route + "/submit", {**body, "attachment_ids": []}).status_code == 422

    unavailable = send(worker, app, "POST", route + "/submit",
                       {"outcome": "unavailable", "description": "虚构未取得说明"})
    assert unavailable.status_code == 201
    first = unavailable.json()["id"]
    assert clients["lead-a"].get(route).status_code == 403
    assert clients["insurer-b"].get(route).status_code == 404
    assert send(insurer, app, "POST", route + "/review", {"version_id": first, "decision": "approve"}).status_code == 409
    assert send(insurer, app, "POST", route + "/review", {"version_id": first, "decision": "reject"}).status_code == 422
    rejected = send(insurer, app, "POST", route + "/review",
                    {"version_id": first, "decision": "reject", "reason": "虚构补充调查要求"})
    assert rejected.json()["status"] == "rework"
    assert worker.get(route + "/versions/" + first).json()["reason"] == "虚构补充调查要求"

    with owner.begin() as db:
        assert one(db, "SELECT task_id FROM billing.normal_fees WHERE task_id = :id", id=task) is None
        execute(db, "UPDATE reports.attachments SET status = 'ready' WHERE id = :id", id=attachment)

    assert send(worker, app, "POST", route + "/continue", {}).json()["status"] == "in_progress"
    submitted = send(worker, app, "POST", route + "/submit", body)
    assert submitted.status_code == 201 and submitted.json()["version_no"] == 2
    second = submitted.json()["id"]
    detail = insurer.get(route + "/versions/" + second).json()
    assert detail["description"] == body["description"]
    assert detail["attachments"] == [{"id": attachment, "media_type": "application/pdf", "byte_size": 10, "page_count": 0}]
    assert send(insurer, app, "POST", route + "/review", {"version_id": first, "decision": "approve"}).status_code == 409

    approval = {"version_id": second, "decision": "approve"}
    with owner.begin() as db:
        execute(db, "REVOKE INSERT ON identity.audit_events FROM investigation_runtime")
    try:
        assert send(insurer, app, "POST", route + "/review", approval).status_code == 503
        with owner.begin() as db:
            assert one(db, "SELECT status FROM work.tasks WHERE id = :id", id=task)["status"] == "pending_review"
            assert one(db, "SELECT task_id FROM billing.normal_fees WHERE task_id = :id", id=task) is None
            assert one(db, "SELECT version_id FROM reports.reviews WHERE version_id = :id", id=second) is None
    finally:
        with owner.begin() as db:
            execute(db, "GRANT INSERT ON identity.audit_events TO investigation_runtime")
    assert send(insurer, app, "POST", route + "/review", approval).json()["status"] == "completed"
    assert send(insurer, app, "POST", route + "/review", approval).status_code == 409
    with owner.begin() as db:
        assert one(db, """SELECT insurance_cents, service_cents, reward_cents
                          FROM billing.normal_fees WHERE task_id = :id""", id=task) == {
            "insurance_cents": 12000, "service_cents": 7000, "reward_cents": 2100,
        }


def test_review_cancel_race_and_unavailable_exit(installation, clients, report_crypto):
    app, owner, _, _, _, _ = installation
    insurer = clients["insurer-a"]
    worker = clients["field-a"]
    task, attachment = seeded_task(installation, file_status="ready")
    route = f"/api/reports/tasks/{task}"
    submitted = send(worker, app, "POST", route + "/submit",
                     {"outcome": "all", "description": "虚构说明", "attachment_ids": [attachment]})
    assert submitted.status_code == 201
    review_body = {"version_id": submitted.json()["id"], "decision": "approve"}

    def action(path_and_payload):
        path, data = path_and_payload
        with api_client(app) as client:
            for cookie in insurer.cookies.jar:
                client.cookies.jar.set_cookie(cookie)
            return send(client, app, "POST", path, data).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(action, [(route + "/review", review_body),
                                         (f"/api/work/tasks/{task}/cancel", {"reason": "虚构取消原因"})]))
    assert sorted(results) == [200, 409]
    with owner.begin() as db:
        status = one(db, "SELECT status FROM work.tasks WHERE id = :id", id=task)["status"]
        fees = one(db, "SELECT count(*) AS n FROM billing.normal_fees WHERE task_id = :id", id=task)["n"]
        assert (status, fees) in {("completed", 1), ("cancelled", 0)}

    ended_task, _ = seeded_task(installation)
    ended_route = f"/api/reports/tasks/{ended_task}"
    unavailable = send(worker, app, "POST", ended_route + "/submit",
                       {"outcome": "unavailable", "description": "虚构无法取得"})
    assert unavailable.status_code == 201
    assert send(insurer, app, "POST", ended_route + "/review", {
        "version_id": unavailable.json()["id"], "decision": "close_unavailable", "reason": "虚构结束原因",
    }).json()["status"] == "ended"
    with owner.begin() as db:
        assert one(db, "SELECT task_id FROM billing.normal_fees WHERE task_id = :id", id=ended_task) is None
