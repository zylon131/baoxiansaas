"""第二轮审计修复回归：审计来源与总览、筛选与导出留痕、登录成功清零尝试计数、机构接口角色校验、报酬当前值。"""
import csv
import io
from datetime import datetime, timedelta, timezone

from app.db import one
from test_w1 import api_client, clients, csrf, installation
from test_w2 import send
from test_w3 import report_crypto, seeded_task


def test_audit_overview_records_actor_source_and_filters(installation, clients, report_crypto):
    app, owner, _, actors, _, _ = installation
    insurer, lead, audit = clients["insurer-a"], clients["lead-a"], clients["audit"]
    worker = actors["field-a"]
    org = next(item["name"] for item in clients["admin"].get("/api/identity/organizations").json()
               if item["id"] == str(actors["lead-a"]["organization_id"]))

    # 一次带来源信息的已审计操作：维护调查员医院覆盖。
    response = lead.put("/api/work/investigators/" + str(worker["id"]) + "/coverage", json={"hospital_ids": []},
                        headers={**csrf(lead, app.state.origin), "X-Forwarded-For": "203.0.113.9, 10.0.0.1",
                                 "User-Agent": "regression-agent/1.0"})
    assert response.status_code == 200, response.text
    latest = audit.get("/api/identity/audit", params={"actor_id": str(actors["lead-a"]["id"])}).json()[0]
    assert latest["action"] == "investigator.coverage" and latest["resource_label"] == worker["login"]
    assert latest["actor_login"] == actors["lead-a"]["login"] and latest["organization_name"] == org
    assert latest["source_ip"] == "203.0.113.9" and latest["user_agent"] == "regression-agent/1.0"

    # 任务类动作的对象显示任务编号，而不是编号串。
    seed, _ = seeded_task(installation)
    with owner.begin() as db:
        ids = one(db, "SELECT case_id, injured_id, hospital_id, investigator_org_id FROM work.tasks WHERE id = :id", id=seed)
    created = send(insurer, app, "POST", "/api/work/tasks", {
        "case_id": str(ids["case_id"]), "injured_id": str(ids["injured_id"]), "hospital_id": str(ids["hospital_id"]),
        "investigator_org_id": str(ids["investigator_org_id"]), "task_type": "initial",
        "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), "instructions": "虚构取证要求",
    })
    assert created.status_code == 201, created.text
    event = audit.get("/api/identity/audit", params={"action": "task.create"}).json()[0]
    assert event["resource_id"] == created.json()["id"] and event["resource_label"] == created.json()["task_number"]

    # 按动作、按操作者筛选：每行都满足条件，总数随响应头返回。
    for params in ({"action": "investigator.coverage"}, {"actor_id": str(actors["lead-a"]["id"])},
                   {"action": "investigator.coverage", "actor_id": str(actors["lead-a"]["id"])}):
        page = audit.get("/api/identity/audit", params=params)
        items = page.json()
        assert len(items) <= 100 and int(page.headers["X-Total-Count"]) >= len(items)
        assert all("action" not in params or item["action"] == "investigator.coverage" for item in items)
        assert all("actor_id" not in params or item["actor_id"] == str(actors["lead-a"]["id"]) for item in items)
    empty = audit.get("/api/identity/audit", params={"action": "no.such_action"})
    assert empty.json() == [] and empty.headers["X-Total-Count"] == "0"
    assert audit.get("/api/identity/audit", params={"action": ""}).status_code == 422

    facets = audit.get("/api/identity/audit/facets").json()
    assert {"action": "task.create", "label": "新建任务草稿"} in facets["actions"]
    assert any(item == {"id": str(actors["lead-a"]["id"]), "login": actors["lead-a"]["login"], "organization": org}
               for item in facets["actors"])
    assert clients["admin"].get("/api/identity/audit/facets").status_code == 403
    assert clients["insurer-a"].get("/api/identity/audit").status_code == 403


def test_audit_export_is_csv_and_audited(installation, clients):
    origin = installation[0].state.origin
    audit, insurer = clients["audit"], clients["insurer-a"]
    response = audit.post("/api/identity/audit/export", headers=csrf(audit, origin))
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:6] == ["发生时间（北京时间）", "操作者账号", "所属机构", "审计动作", "动作代码", "对象"]
    assert len(rows) > 1 and all(len(row) == len(rows[0]) for row in rows)
    # 测试库跨次运行保留数据，只看本次审计账号的导出记录。
    auditor = installation[3]["audit"]
    exported = audit.get("/api/identity/audit", params={"action": "audit.export", "actor_id": str(auditor["id"])}).json()
    assert len(exported) == 1 and exported[0]["details"]["rows"] == len(rows) - 1
    assert exported[0]["actor_login"] == auditor["login"]
    assert clients["insurer-a"].post("/api/identity/audit/export", headers=csrf(insurer, origin)).status_code == 403
    assert clients["admin"].post("/api/identity/audit/export", headers=csrf(clients["admin"], origin)).status_code == 403
    # 导出只追加一条记录，本身不出现在导出内容里。
    # 动作名称列用业务名称，代码列保留原始动作，便于检索。
    code_index, label_index = rows[0].index("动作代码"), rows[0].index("审计动作")
    assert all(row[label_index] != row[code_index] for row in rows[1:])


def test_successful_logins_do_not_exhaust_account_limit(installation):
    app, _, _, actors, _, _ = installation
    actor = actors["insurer-a"]
    client = api_client(app)
    for _ in range(9):
        accepted = client.post("/api/auth/login", json={"login": actor["login"], "password": actor["password"]},
                               headers=csrf(client, app.state.origin))
        assert accepted.status_code == 200, accepted.text
    # 连续失败仍然受限：第 9 次错误口令被限流。
    stranger = api_client(app)
    for attempt in range(9):
        denied = stranger.post("/api/auth/login", json={"login": actor["login"], "password": "wrong-" + "x" * 20},
                               headers=csrf(stranger, app.state.origin))
        assert denied.status_code == (429 if attempt == 8 else 401), denied.text
    client.close()
    stranger.close()


def test_organization_and_partnership_role_checks(clients):
    insurer, admin = clients["insurer-a"], clients["admin"]
    visible = insurer.get("/api/identity/organizations")
    assert visible.status_code == 200 and {item["kind"] for item in visible.json()} == {"insurer"}
    # 合作关系按行级安全返回本机构的有效合作；管理员可见全部（含已停用）。
    assert len(insurer.get("/api/identity/partnerships").json()) < len(admin.get("/api/identity/partnerships").json())
    assert any(item["kind"] == "platform" for item in admin.get("/api/identity/organizations").json())


def test_current_reward_endpoint(installation, clients):
    app = installation[0]
    admin, insurer = clients["admin"], clients["insurer-a"]
    task, _ = seeded_task(installation)
    route = "/api/billing/prices/tasks/" + str(task) + "/reward"
    current = admin.get(route)
    assert current.status_code == 200
    assert current.json() == {"task_type": "initial", "assignee_id": str(installation[3]["field-a"]["id"]),
                              "base_cents": 2100, "cents": 2100}
    assert insurer.get(route).status_code == 403
    changed = send(admin, app, "POST", route, {"cents": 2600, "reason": "虚构调整原因"})
    assert changed.status_code == 200 and changed.json()["previous_cents"] == 2100
    assert admin.get(route).json() == {"task_type": "initial", "assignee_id": str(installation[3]["field-a"]["id"]),
                                       "base_cents": 2100, "cents": 2600}
    assert admin.get("/api/billing/prices/tasks/00000000-0000-0000-0000-000000000000/reward").status_code == 409
