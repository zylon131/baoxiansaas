from csv import DictReader
from decimal import Decimal
from io import StringIO
from secrets import token_urlsafe
from uuid import uuid4

from app.db import execute, many, one, set_actor
from test_w1 import api_client, clients, installation
from test_w2 import send
from test_w3 import report_crypto, seeded_task


def test_prices_approve_adjusted_reward_and_export(installation, clients, report_crypto):
    app, owner, runtime, actors, orgs, _ = installation
    admin, worker, insurer = (clients[key] for key in ("admin", "field-a", "insurer-a"))
    task, attachment = seeded_task(installation, file_status="ready")
    bill = "/api/billing"
    org = orgs["insurer-a"]["id"]
    actor_id = actors["field-a"]["id"]
    price = {"cents": 19900, "reason": "虚构机构价格调整"}
    prices = f"{bill}/prices/organizations/{org}/initial"
    assert send(insurer, app, "PUT", prices, price).status_code == 403
    assert send(admin, app, "PUT", prices, price).status_code == 204
    assert send(admin, app, "PUT", prices, {**price, "cents": 21600}).status_code == 204
    rate = {"cents": 4200, "reason": "虚构调查员标准报酬"}
    assert send(admin, app, "PUT", f"{bill}/prices/investigators/{actor_id}/initial", rate).status_code == 204
    assert {"investigator_id": str(actor_id), "task_type": "initial", "cents": 4200} in admin.get(
        bill + "/prices",
    ).json()["investigators"]
    change = f"{bill}/prices/tasks/{task}/reward"
    payload = {"cents": 2400, "reason": "虚构额外作业"}
    assert send(clients["lead-a"], app, "POST", change, payload).status_code == 403
    first = send(admin, app, "POST", change, payload)
    assert first.status_code == 200, first.text
    assert first.json() == {"assignment": 1, "previous_cents": 2100, "cents": 2400}
    assert send(admin, app, "POST", change, {**payload, "cents": 2600}).json()["previous_cents"] == 2400
    report = f"/api/reports/tasks/{task}"
    sent = send(worker, app, "POST", report + "/submit",
                {"outcome": "partial", "description": "虚构附件说明", "attachment_ids": [attachment]})
    approved = send(insurer, app, "POST", report + "/review",
                    {"version_id": sent.json()["id"], "decision": "approve"})
    assert approved.status_code == 200, approved.text
    assert send(admin, app, "POST", change, payload).status_code == 409
    with owner.begin() as db:
        rollup = one(db, "SELECT insurance_cents, service_cents, reward_cents FROM billing.normal_fees WHERE task_id = :id", id=task)
        assert rollup == {"insurance_cents": 12000, "service_cents": 7000, "reward_cents": 2600}
        history = many(db, "SELECT cents FROM billing.reward_adjustments WHERE task_id = :id ORDER BY id", id=task)
        assert [row["cents"] for row in history] == [2400, 2600]
        assert one(db, "SELECT reward_cents FROM work.task_assignments WHERE task_id = :id", id=task) == {"reward_cents": 2100}
        execute(db, "UPDATE billing.normal_fees SET completed_at = '2026-12-01 16:00:00+00' WHERE task_id = :id", id=task)

    day = "?start=2026-12-02&end=2026-12-02"
    before_midnight = "?start=2026-12-01&end=2026-12-01"
    assert insurer.get(bill + "/fees" + before_midnight).json()["count"] == 0
    assert clients["insurer-b"].get(bill + "/fees" + day).json()["rows"] == []
    assert clients["field-b"].get(bill + "/fees" + day).json()["rows"] == []
    assert clients["audit"].get(bill + "/fees" + day).status_code == 403
    own = insurer.get(bill + "/fees" + day).json()
    assert own["count"] == 1 and own["totals"] == {"insurance_cents": 12000}
    assert own["by_type"] == {"initial": {"count": 1, "insurance_cents": 12000}}
    assert "reward_cents" not in own["rows"][0] and "service_cents" not in own["rows"][0]
    worker_fees = worker.get(bill + "/fees" + day).json()
    assert worker_fees["totals"] == {"reward_cents": 2600} and not worker_fees["can_export"]
    assert admin.get(bill + "/fees" + day).json()["rows"] == []
    assert clients["lead-a"].get(bill + "/fees" + day).json()["totals"] == {"reward_cents": 2600, "service_cents": 7000}
    assert insurer.get(bill + "/fees" + day + "&task_type=follow_up").json()["count"] == 0
    assert insurer.get(bill + "/fees" + day + f"&organization_id={orgs['insurer-b']['id']}").json()["count"] == 0
    assert send(worker, app, "POST", bill + "/fees/export" + day, {}).status_code == 403
    export = send(insurer, app, "POST", bill + "/fees/export" + day, {})
    assert export.status_code == 200
    rows = list(DictReader(StringIO(export.content.decode("utf-8-sig"))))
    assert sum(int(Decimal(row["委托费（元）"]) * 100) for row in rows) == own["totals"]["insurance_cents"]
    assert rows[0]["任务编号"] == own["rows"][0]["task_number"]
    assert "伤员" not in export.text and "联系方式" not in export.text

    login = "finance-" + uuid4().hex
    password = token_urlsafe(20)
    response = send(admin, app, "POST", "/api/identity/users", {
        "login": login, "password": password, "organization_id": str(orgs["platform"]["id"]), "roles": ["finance"],
    })
    assert response.status_code == 201, response.text
    with api_client(app) as finance:
        assert send(finance, app, "POST", "/api/auth/login", {"login": login, "password": password}).status_code == 200
        finance_result = finance.get(bill + "/fees" + day + f"&organization_id={org}").json()
        assert finance_result["totals"] == {"insurance_cents": 12000, "service_cents": 7000, "margin_cents": 5000}
        assert str(org) in {item["id"] for item in finance.get(bill + "/fees/organizations").json()}

    with runtime.begin() as db:
        set_actor(db, actors["insurer-b"])
        assert one(db, "SELECT task_id FROM billing.normal_fees WHERE task_id = :id", id=task) is None
    with owner.begin() as db:
        assert one(db, "SELECT action FROM identity.audit_events WHERE action = 'billing.export' AND actor_id = :id",
                   id=actors["insurer-a"]["id"]) == {"action": "billing.export"}
