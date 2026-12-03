"""第五轮回归：案件伤员列表返回伤员全名（不脱敏）并留痕；加密保护服务不可用时整页失败。"""
from uuid import uuid4

import pytest

from app.security.fields import FieldCrypto
from test_w1 import clients, installation
from test_w2 import TestKeyProvider, send


@pytest.fixture(scope="module")
def module_crypto(installation):
    installation[0].state.fields = FieldCrypto(TestKeyProvider())
    yield
    installation[0].state.fields = None


def test_case_injured_list_shows_full_names(installation, clients, module_crypto):
    app, _, _, actors, _, _ = installation
    insurer, audit = clients["insurer-a"], clients["audit"]
    work = "/api/work"
    tail = uuid4().hex[:8]
    hospital = send(clients["admin"], app, "POST", work + "/hospitals", {"name": "虚构医院-" + tail}).json()["id"]
    case = send(insurer, app, "POST", work + "/cases", {"case_number": "R5-" + tail}).json()["id"]
    names = ["虚构伤员甲乙", "虚构伤员丙"]
    for name in names:
        added = send(insurer, app, "POST", f"{work}/cases/{case}/injured", {"name": name, "hospital_id": hospital})
        assert added.status_code == 201, added.text

    # 伤员列表返回全名，不再有脱敏字段；读一次列表记一条审计。
    listed = insurer.get(f"{work}/cases/{case}/injured")
    assert listed.status_code == 200, listed.text
    assert [row["name"] for row in listed.json()] == names
    assert all("masked_name" not in row and "phone" not in row for row in listed.json())
    events = audit.get("/api/identity/audit", params={
        "action": "injury.list", "actor_id": str(actors["insurer-a"]["id"])}).json()
    assert len(events) == 1 and events[0]["resource_id"] == case and events[0]["details"] == {"count": 2}
    # 别家保险公司读不到。
    assert clients["insurer-b"].get(f"{work}/cases/{case}/injured").status_code == 404

    # 加密保护服务不可用时整页失败，不返回去掉姓名的半截数据。
    working, app.state.fields = app.state.fields, FieldCrypto(TestKeyProvider())
    try:
        assert insurer.get(f"{work}/cases/{case}/injured").status_code == 503
    finally:
        app.state.fields = working
