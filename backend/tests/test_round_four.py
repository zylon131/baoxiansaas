"""第四轮回归：主管派单前可读委托调查要求；任务列表带伤员全名（保险公司、本人在途任务）并留痕。"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.security.fields import FieldCrypto
from test_w1 import clients, installation
from test_w2 import TestKeyProvider, send

NIL_RESOURCE = "00000000-0000-0000-0000-000000000000"


@pytest.fixture(scope="module")
def module_crypto(installation):
    """本模块的用例共用一把密钥：同一个保险公司的列表要能解开前一个用例写入的伤员姓名。"""
    installation[0].state.fields = FieldCrypto(TestKeyProvider())
    yield
    installation[0].state.fields = None


def set_prices(app, admin, orgs, worker):
    for path in (f"/api/billing/prices/organizations/{orgs['insurer-a']['id']}/initial",
                 f"/api/billing/prices/organizations/{orgs['team-a']['id']}/initial",
                 f"/api/billing/prices/investigators/{worker}/initial"):
        priced = send(admin, app, "PUT", path, {"cents": 2000, "reason": "虚构：回归用价格"})
        assert priced.status_code == 204, priced.text


def published_task(app, clients, orgs, tail, *, name, instructions):
    """保险公司甲建案、录伤员、发单并发布，返回任务编号。草稿阶段主管读不到。"""
    insurer, root, lead = clients["insurer-a"], clients["admin"], clients["lead-a"]
    work = "/api/work"
    hospital = send(root, app, "POST", work + "/hospitals", {"name": "虚构医院-" + tail}).json()["id"]
    case = send(insurer, app, "POST", work + "/cases", {"case_number": "R4-" + tail}).json()["id"]
    injured = send(insurer, app, "POST", f"{work}/cases/{case}/injured",
                   {"name": name, "hospital_id": hospital}).json()["id"]
    task = send(insurer, app, "POST", work + "/tasks", {
        "case_id": case, "injured_id": injured, "hospital_id": hospital,
        "investigator_org_id": str(orgs["team-a"]["id"]), "task_type": "initial",
        "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "department": "虚构科室", "contact": "虚构联系方式", "instructions": instructions, "notes": "虚构内部备注",
    })
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    assert lead.get(f"{work}/tasks/{task_id}").status_code == 404
    published = send(insurer, app, "POST", f"{work}/tasks/{task_id}/publish", {})
    assert published.status_code == 200, published.text
    return task_id


def test_supervisor_reads_instructions_before_dispatch(installation, clients, module_crypto):
    app, _, _, actors, orgs, _ = installation
    insurer, lead, field, admin = clients["insurer-a"], clients["lead-a"], clients["field-a"], clients["admin"]
    worker = actors["field-a"]["id"]
    set_prices(app, admin, orgs, worker)
    instructions = "虚构：核实入院记录与手术记录"
    task_id = published_task(app, clients, orgs, uuid4().hex[:8], name="虚构伤员丙", instructions=instructions)
    task = f"/api/work/tasks/{task_id}"

    # 主管：读得到调查要求；科室、联系方式、保险内部备注与伤员信息照旧不返回。
    view = lead.get(task)
    assert view.status_code == 200, view.text
    assert view.json()["instructions"] == instructions
    assert not {"department", "contact", "notes", "injured_contact"} & view.json().keys()

    # 平台管理员、别家公司的调查员照旧读不到调查要求。
    assert "instructions" not in admin.get(task).json()
    assert clients["field-b"].get(task).status_code == 404

    # 保险公司与被派调查员的口径不变。
    assert send(lead, app, "POST", task + "/assign", {"investigator_id": str(worker)}).status_code == 200
    assigned = field.get(task).json()
    assert assigned["instructions"] == instructions and assigned["department"] == "虚构科室"
    assert "notes" not in assigned and assigned["injured_contact"]["name"] == "虚构伤员丙"
    own = insurer.get(task).json()
    assert own["instructions"] == instructions and own["notes"] == "虚构内部备注"

    # 主管读调查要求留痕：操作者是主管本人，对象是这条任务。
    reads = clients["audit"].get("/api/identity/audit", params={
        "action": "task.read_sensitive", "actor_id": str(actors["lead-a"]["id"])}).json()
    assert any(event["resource_id"] == str(task_id) for event in reads)


def test_task_lists_carry_injured_names(installation, clients, module_crypto):
    app, _, _, actors, orgs, _ = installation
    insurer, lead, field, admin, audit = (clients[key] for key in ("insurer-a", "lead-a", "field-a", "admin", "audit"))
    worker = actors["field-a"]["id"]
    work = "/api/work"
    set_prices(app, admin, orgs, worker)
    tail = uuid4().hex[:8]
    first = published_task(app, clients, orgs, tail, name="虚构伤员全名甲", instructions="虚构要求甲")
    second = published_task(app, clients, orgs, tail + "b", name="虚构伤员全名乙", instructions="虚构要求乙")
    assert send(lead, app, "POST", f"{work}/tasks/{first}/assign", {"investigator_id": str(worker)}).status_code == 200

    # 保险公司：任务列表每行带伤员全名，不脱敏；读一次列表记一条审计，不逐行记。
    rows = {item["id"]: item for item in insurer.get(work + "/tasks").json()}
    assert {rows[first]["injured_name"], rows[second]["injured_name"]} == {"虚构伤员全名甲", "虚构伤员全名乙"}
    events = audit.get("/api/identity/audit", params={
        "action": "task.list_names", "actor_id": str(actors["insurer-a"]["id"])}).json()
    assert len(events) == 1 and events[0]["resource_id"] == NIL_RESOURCE
    assert events[0]["details"] == {"count": len(rows), "scope": "insurer"}
    # 审计总览里对象名称按条数拼出，不显示一串编号。
    assert events[0]["resource_label"] == f"任务列表（{len(rows)} 条）"
    found = insurer.get(work + "/tasks", params={"number": rows[first]["task_number"][:14]}).json()
    assert len(found) == 1 and found[0]["injured_name"] == "虚构伤员全名甲"

    # 调查员：只有派给本人且在途的任务带姓名（上一个用例派给他的任务也在其中）。
    mine = {item["id"]: item for item in field.get(work + "/tasks", params={"mine": True}).json()}
    assert first in mine and second not in mine
    assert all(item["injured_name"] for item in mine.values()) and mine[first]["injured_name"] == "虚构伤员全名甲"
    events = audit.get("/api/identity/audit", params={
        "action": "task.list_names", "actor_id": str(worker)}).json()
    assert len(events) == 1 and events[0]["details"] == {"count": len(mine), "scope": "mine"}

    # 主管与平台的列表不带姓名。
    assert all("injured_name" not in item for item in lead.get(work + "/tasks").json())
    assert all("injured_name" not in item for item in admin.get(work + "/tasks").json())
    assert {"action": "task.list_names", "label": "查看任务列表（含伤员姓名）"} in audit.get(
        "/api/identity/audit/facets").json()["actions"]

    # 加密保护服务不可用时，带姓名的列表整体失败，不返回去掉姓名的半截数据。
    working, app.state.fields = app.state.fields, FieldCrypto(TestKeyProvider())
    try:
        assert insurer.get(work + "/tasks").status_code == 503
        assert field.get(work + "/tasks", params={"mine": True}).status_code == 503
    finally:
        app.state.fields = working


def test_insurer_search_by_case_and_name(installation, clients, module_crypto):
    """龙哥 2026-12-11：保险公司按案件内部编号、伤员姓名或任务编号查。
    姓名加密存储，在应用内解密比对（范围限本机构数据），主管与平台仍只按任务编号查。"""
    app, _, _, actors, orgs, _ = installation
    insurer, lead = clients["insurer-a"], clients["lead-a"]
    work = "/api/work"
    set_prices(app, clients["admin"], orgs, actors["field-a"]["id"])
    tail = uuid4().hex[:8]
    task_id = published_task(app, clients, orgs, tail, name="虚构搜索伤员钱一", instructions="虚构搜索要求")

    # 案件内部编号模糊命中
    by_case = insurer.get(work + "/tasks", params={"number": "R4-" + tail[:4]})
    assert by_case.status_code == 200
    assert task_id in [row["id"] for row in by_case.json()]

    # 伤员姓名：全名与片段都命中，行上带全名；总数头随筛选变化
    by_name = insurer.get(work + "/tasks", params={"number": "虚构搜索伤员钱一"})
    assert by_name.headers["X-Total-Count"] == "1"
    assert [row["id"] for row in by_name.json()] == [task_id]
    assert by_name.json()[0]["injured_name"] == "虚构搜索伤员钱一"
    assert task_id in [row["id"] for row in insurer.get(
        work + "/tasks", params={"number": "搜索伤员"}).json()]

    # 主管只按任务编号查：同一案件编号查不到这条任务（范围边界）
    lead_rows = lead.get(work + "/tasks", params={"number": "R4-" + tail[:4]}).json()
    assert all(row["id"] != task_id for row in lead_rows)

    # 姓名解密比对留痕：动作相同，scope 区分为 insurer_search
    events = clients["audit"].get("/api/identity/audit", params={
        "action": "task.list_names", "actor_id": str(actors["insurer-a"]["id"])}).json()
    assert any(event["details"].get("scope") == "insurer_search" for event in events)

    # 解密保护不可用时，搜索整体 503，不返回半截结果
    working, app.state.fields = app.state.fields, FieldCrypto(TestKeyProvider())
    try:
        broken = insurer.get(work + "/tasks", params={"number": "搜索伤员"})
        assert broken.status_code == 503
    finally:
        app.state.fields = working
