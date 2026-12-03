"""审计修复回归：列表分页与总数、KPI 统计口径、按视图筛选、派单缺价预检、重查草稿带入与附件沿用。"""
import json
from uuid import uuid4

from app.db import execute
from test_w1 import clients, installation
from test_w2 import send
from test_w3 import report_crypto, seeded_task


def seed_bulk(installation, rows):
    """为虚构保险公司甲批量建任务；rows 为 (状态, 是否超期)。伤员姓名按正式路径加密，任务列表要解出全名。"""
    app, owner, _, actors, orgs, _ = installation
    case, injury, hospital = uuid4(), uuid4(), uuid4()
    insurer = orgs["insurer-a"]["id"]
    with owner.begin() as db:
        execute(db, "INSERT INTO work.hospitals (id, name) VALUES (:id, :name)", id=hospital, name="虚构医院-" + hospital.hex)
        execute(db, "INSERT INTO work.cases (id, insurer_id, owner_id, case_number) VALUES (:id, :org, :owner, :number)",
                id=case, org=insurer, owner=actors["insurer-a"]["id"], number=case.hex)
        execute(db, """INSERT INTO work.injured (id, case_id, insurer_id, hospital_id, sealed_fields)
                       VALUES (:id, :case, :org, :hospital, CAST(:sealed AS jsonb))""",
                id=injury, case=case, org=insurer, hospital=hospital,
                sealed=json.dumps(app.state.fields.seal(insurer, injury, "injury", {"name": "虚构批量伤员"})))
        for status, overdue in rows:
            execute(db, """INSERT INTO work.tasks (id, case_id, insurer_id, injured_id, hospital_id, investigator_org_id,
                               assignee_id, task_type, status, due_at, sealed_fields, insurance_cents, service_cents, published_at)
                           VALUES (:id, :case, :org, :injury, :hospital, :company, :worker, 'initial', :status,
                                   now() + (:days * interval '1 day'), '{}'::jsonb, 12000, 7000, now())""",
                    id=uuid4(), case=case, org=insurer, injury=injury, hospital=hospital,
                    company=orgs["team-a"]["id"], worker=actors["field-a"]["id"] if status != "pending_dispatch" else None,
                    status=status, days=-3 if overdue else 3)


def test_task_list_paging_stats_and_views(installation, clients, report_crypto):
    app, owner, _, actors, orgs, _ = installation
    insurer, admin, worker = (clients[key] for key in ("insurer-a", "admin", "field-a"))
    work = "/api/work"
    seed_bulk(installation, [("pending_dispatch", False)] * 102 + [("in_progress", True)] * 3 + [("completed", False)] * 2)

    first = insurer.get(work + "/tasks")
    assert len(first.json()) == 100 and first.headers["X-Total-Count"] == "107"
    # 任务列表每行带伤员全名（不脱敏）。
    assert all(item["injured_name"] == "虚构批量伤员" for item in first.json())
    assert len(insurer.get(work + "/tasks", params={"offset": 100}).json()) == 7
    assert insurer.get(work + "/tasks", params={"offset": -1}).status_code == 422

    stats = insurer.get(work + "/tasks/stats").json()
    assert stats == {"total": 107, "pending_review": 0, "pending_dispatch": 102, "in_progress": 3, "rework": 0,
                     "completed": 2, "active": 105, "overdue": 3}
    views = {
        "overdue": ("3", lambda item: item["overdue"]),
        "active": ("105", lambda item: item["status"] in ("pending_dispatch", "in_progress")),
        "done": ("2", lambda item: item["status"] == "completed"),
        "focus": ("0", lambda item: False),
    }
    for view, (total, allowed) in views.items():
        response = insurer.get(work + "/tasks", params={"view": view})
        assert response.headers["X-Total-Count"] == total
        assert len(response.json()) == min(int(total), 100)
        assert all(allowed(item) for item in response.json())

    # 搜索只影响列表，KPI 统计口径不变。
    number = first.json()[0]["task_number"]
    found = insurer.get(work + "/tasks", params={"number": number[:12]})
    assert len(found.json()) == 1 and found.headers["X-Total-Count"] == "1"
    assert insurer.get(work + "/tasks/stats").json()["total"] == 107

    # 平台只看已发布任务的进度，不返回医院等业务字段；调查员只看本人任务。
    platform = admin.get(work + "/tasks/stats").json()
    assert platform["total"] >= 107 and platform["pending_dispatch"] >= 102
    assert all("hospital_id" not in item and "insurer_id" not in item for item in admin.get(work + "/tasks").json())
    assert admin.get(work + "/tasks", params={"view": "overdue"}).headers["X-Total-Count"] == str(platform["overdue"])
    mine = worker.get(work + "/tasks", params={"mine": True})
    assert len(mine.json()) == 3 and mine.headers["X-Total-Count"] == "3"
    assert all(item["injured_name"] == "虚构批量伤员" for item in mine.json())

    # 案件列表同样分页并带总数。
    with owner.begin() as db:
        for _ in range(103):
            number = uuid4().hex
            execute(db, "INSERT INTO work.cases (insurer_id, owner_id, case_number) VALUES (:org, :owner, :number)",
                    org=orgs["insurer-a"]["id"], owner=actors["insurer-a"]["id"], number=number)
    cases = insurer.get(work + "/cases")
    total = int(cases.headers["X-Total-Count"])
    assert len(cases.json()) == 100 and total == 104
    assert len(insurer.get(work + "/cases", params={"offset": 100}).json()) == 4


def test_dispatch_roster_reports_configured_rates(installation, clients):
    app, _, _, actors, _, _ = installation
    lead, admin = clients["lead-a"], clients["admin"]
    work = "/api/work"
    roster = {item["id"]: item for item in lead.get(work + "/investigators").json()}
    field = str(actors["field-a"]["id"])
    assert roster[field]["rated_types"] == []

    rate = {"cents": 1800, "reason": "虚构调查员标准报酬"}
    assert send(admin, app, "PUT", f"/api/billing/prices/investigators/{field}/initial", rate).status_code == 204
    roster = {item["id"]: item for item in lead.get(work + "/investigators").json()}
    assert roster[field]["rated_types"] == ["initial"]


def test_rework_resume_prefills_draft_and_allows_reused_files(installation, clients, report_crypto):
    app, _, _, _, _, _ = installation
    insurer, worker = clients["insurer-a"], clients["field-a"]
    task, attachment = seeded_task(installation, file_status="ready")
    route = f"/api/reports/tasks/{task}"
    body = {"outcome": "partial", "description": "虚构首版说明", "attachment_ids": [attachment]}
    first = send(worker, app, "POST", route + "/submit", body).json()["id"]
    send(insurer, app, "POST", route + "/review",
         {"version_id": first, "decision": "reject", "reason": "虚构驳回原因"})

    # 驳回原因对在册调查员可读；待重查状态不能直接改草稿。
    assert worker.get(route + "/versions/" + first).json()["reason"] == "虚构驳回原因"
    assert worker.get(route + "/draft").status_code == 409

    assert send(worker, app, "POST", route + "/continue", {}).status_code == 200
    draft = worker.get(route + "/draft").json()
    assert draft["outcome"] == "partial" and draft["description"] == "虚构首版说明"

    # 新版本可以直接沿用上一版已就绪的附件，不必重新上传。
    second = send(worker, app, "POST", route + "/submit",
                   {"outcome": "all", "description": "虚构首版说明（补充）", "attachment_ids": [attachment]})
    assert second.status_code == 201 and second.json()["version_no"] == 2
    assert worker.get(route + "/versions/" + second.json()["id"]).json()["attachments"][0]["id"] == attachment

    # KPI 口径：待审核属于未终结任务，统计数必须与点击卡片后的列表总数一致。
    stats = worker.get("/api/work/tasks/stats").json()
    active = worker.get("/api/work/tasks", params={"view": "active"})
    assert stats["active"] == int(active.headers["X-Total-Count"])
    assert any(item["status"] == "pending_review" for item in active.json())


def test_audit_list_paging_and_result_filter(installation, clients):
    audit = clients["audit"]
    everything = audit.get("/api/identity/audit")
    total = int(everything.headers["X-Total-Count"])
    assert len(everything.json()) == min(total, 100)
    assert audit.get("/api/identity/audit", params={"offset": -1}).status_code == 422
    assert audit.get("/api/identity/audit", params={"result": "other"}).status_code == 422
    counts = {}
    for result in ("success", "denied"):
        response = audit.get("/api/identity/audit", params={"result": result})
        counts[result] = int(response.headers["X-Total-Count"])
        assert all(item["result"] == result for item in response.json())
    assert sum(counts.values()) == total
