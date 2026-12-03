"""第三轮回归：调查公司主管只能维护本公司调查员的报酬；演示账号创建带口令与验证器。"""
from uuid import uuid4

import pyotp

from demo.seed import create_account
from test_w1 import api_client, clients, csrf, installation
from test_w2 import send


def test_supervisor_maintains_only_own_company_rates(installation, clients):
    app, _, _, actors, orgs, _ = installation
    lead, worker, admin = clients["lead-a"], clients["field-a"], clients["admin"]
    own, other = actors["field-a"]["id"], actors["field-b"]["id"]
    bill = "/api/billing/prices"

    # 主管只拿到本公司调查员的报酬，拿不到任何机构的委托价与服务价；其他角色仍不可见。
    visible = lead.get(bill)
    assert visible.status_code == 200
    assert visible.json()["organizations"] == []
    assert all(row["investigator_id"] != str(other) for row in visible.json()["investigators"])
    assert worker.get(bill).status_code == 403
    assert clients["insurer-a"].get(bill).status_code == 403

    # 本公司调查员：可以设置，随后能读到，派单名录也显示已配该类型报酬。
    rate = {"cents": 3300, "reason": "虚构：本公司调查员报酬调整"}
    assert send(lead, app, "PUT", f"{bill}/investigators/{own}/follow_up", rate).status_code == 204
    assert {"investigator_id": str(own), "task_type": "follow_up", "cents": 3300} in lead.get(bill).json()["investigators"]
    roster = {member["id"]: member for member in lead.get("/api/work/investigators").json()}
    assert "follow_up" in roster[str(own)]["rated_types"]

    # 别家公司的人员、机构价格：主管都不能改。
    assert send(lead, app, "PUT", f"{bill}/investigators/{other}/initial", rate).status_code == 404
    assert send(lead, app, "PUT", f"{bill}/organizations/{orgs['insurer-a']['id']}/initial", rate).status_code == 403

    # 平台管理员不受机构限制，全量可见；主管仍看不到别家公司的报酬。
    assert send(admin, app, "PUT", f"{bill}/investigators/{other}/initial", rate).status_code == 204
    everything = admin.get(bill).json()
    other_rate = {"investigator_id": str(other), "task_type": "initial", "cents": 3300}
    assert everything["organizations"] and other_rate in everything["investigators"]
    assert all(row["investigator_id"] != str(other) for row in lead.get(bill).json()["investigators"])

    # 主管的调价记入审计，操作者是主管本人。
    trail = clients["audit"].get("/api/identity/audit", params={
        "action": "billing.investigator_rate", "actor_id": str(actors["lead-a"]["id"])}).json()
    assert trail and all(event["actor_login"] == actors["lead-a"]["login"] for event in trail)
    assert all(event["resource_id"] == str(own) for event in trail)


def test_demo_account_creation_sets_password_and_authenticator(installation):
    app, owner, _, _, orgs, _ = installation
    suffix = uuid4().hex[:6]
    seeded = "demo-auditor-" + suffix
    plain = "demo-reader-" + suffix
    password = "Fictional-" + uuid4().hex[:12]
    seed = pyotp.random_base32()
    with owner.begin() as db:
        create_account(db, app.state.cipher, orgs["platform"]["id"], "platform", "auditor-" + suffix,
                       "security_auditor", password, seed)
        create_account(db, app.state.cipher, orgs["platform"]["id"], "platform", "reader-" + suffix,
                       "security_auditor", password)

    # 有验证器种子的账号先要动态码；登录后能读审计总览。
    client = api_client(app)
    headers = csrf(client, app.state.origin)
    login = {"login": seeded, "password": password}
    challenged = client.post("/api/auth/login", json=login, headers=headers)
    assert challenged.status_code == 401 and challenged.json()["detail"]["code"] == "mfa_required"
    accepted = client.post("/api/auth/login", json={**login, "otp": pyotp.TOTP(seed).now()}, headers=headers)
    assert accepted.status_code == 200, accepted.text
    assert client.get("/api/identity/audit/facets").status_code == 200
    client.close()

    # 审计属于特权角色：没有登记验证器的账号不能登录，必须先由管理员登记。
    client = api_client(app)
    refused = client.post("/api/auth/login", json={"login": plain, "password": password},
                          headers=csrf(client, app.state.origin))
    assert refused.status_code == 403 and "登记验证器" in refused.json()["detail"]
    client.close()
