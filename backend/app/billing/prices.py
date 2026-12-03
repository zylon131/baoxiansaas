from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app.db import execute, many, one
from app.identity.auth import ActorTransaction
from app.identity.manage import WRITE, absent, require
from app.security.audit import audit
from app.work.catalog import Trimmed
from app.work.tasks import TaskType

router = APIRouter(prefix="/api/billing/prices")


class PriceForm(Trimmed):
    cents: int = Field(ge=0, le=1_000_000_000, strict=True)
    reason: str = Field(min_length=1, max_length=500)


@router.get("")
def prices(transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin", "supervisor")
    investigators = many(db, "SELECT investigator_id, task_type, cents FROM work.investigator_rates")
    if "platform_admin" not in actor["roles"]:
        # 调查公司主管只看本公司调查员的报酬（行级安全已限定为本机构）；委托价与服务价由平台制定。
        return {"organizations": [], "investigators": investigators}
    return {"organizations": many(db, "SELECT organization_id, task_type, cents FROM work.organization_prices"),
            "investigators": investigators}


@router.put("/organizations/{organization_id}/{task_type}", dependencies=WRITE, status_code=204)
def organization_price(organization_id: UUID, task_type: TaskType, payload: PriceForm, request: Request,
                       transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    organization = one(db, """SELECT kind FROM identity.organizations WHERE id = :id AND active
                               AND kind <> 'platform' FOR UPDATE""", id=organization_id)
    if organization is None:
        raise absent("机构")
    previous = one(db, """SELECT cents FROM work.organization_prices
                           WHERE organization_id = :id AND task_type = :type""", id=organization_id, type=task_type)
    execute(db, """INSERT INTO work.organization_prices (organization_id, organization_kind, task_type, cents)
                   VALUES (:id, :kind, :type, :cents)
                   ON CONFLICT (organization_id, task_type) DO UPDATE SET cents = EXCLUDED.cents""",
            id=organization_id, type=task_type, kind=organization["kind"], cents=payload.cents)
    audit(db, actor, request, "billing.organization_price", organization_id,
          details={"task_type": task_type, "previous_cents": previous and previous["cents"],
                   "cents": payload.cents, "reason": payload.reason})


@router.put("/investigators/{user_id}/{task_type}", dependencies=WRITE, status_code=204)
def investigator_rate(user_id: UUID, task_type: TaskType, payload: PriceForm, request: Request,
                      transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin", "supervisor")
    # 调查公司主管只能维护本公司调查员的报酬；平台管理员不限机构。
    platform = "platform_admin" in actor["roles"]
    user = one(db, """SELECT u.organization_id FROM identity.users u
                     JOIN identity.organizations o ON o.id = u.organization_id AND o.active
                     WHERE u.id = :id AND u.active AND (:platform OR u.organization_id = :org)
                       AND EXISTS (
                         SELECT 1 FROM identity.user_roles r WHERE r.user_id = u.id AND r.role = 'investigator'
                     ) FOR UPDATE OF u""", id=user_id, platform=platform, org=actor["organization_id"])
    if user is None:
        raise absent("调查员")
    previous = one(db, """SELECT cents FROM work.investigator_rates
                           WHERE investigator_id = :id AND task_type = :type""", id=user_id, type=task_type)
    execute(db, """INSERT INTO work.investigator_rates (investigator_id, organization_id, task_type, cents)
                   VALUES (:id, :organization, :type, :cents)
                   ON CONFLICT (investigator_id, task_type) DO UPDATE SET cents = EXCLUDED.cents""",
            id=user_id, type=task_type, organization=user["organization_id"], cents=payload.cents)
    audit(db, actor, request, "billing.investigator_rate", user_id,
          details={"task_type": task_type, "previous_cents": previous and previous["cents"],
                   "cents": payload.cents, "reason": payload.reason})


@router.get("/tasks/{task_id}/reward")
def task_reward(task_id: UUID, transaction: ActorTransaction):
    """当前执行人本次派单的报酬，供调整前展示与带入默认值。"""
    db, actor = transaction
    require(actor, "platform_admin")
    current = one(db, "SELECT * FROM billing.current_reward(:task)", task=task_id)
    if current is None:
        raise HTTPException(409, "当前任务没有可调整的派单报酬。")
    return current


@router.post("/tasks/{task_id}/reward", dependencies=WRITE)
def adjust_reward(task_id: UUID, payload: PriceForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    result = one(db, "SELECT * FROM billing.adjust_reward(:task, :cents, :reason)",
                 task=task_id, cents=payload.cents, reason=payload.reason)
    if result is None:
        raise HTTPException(409, "当前任务没有可调整的派单报酬。")
    audit(db, actor, request, "billing.adjust_reward", task_id, details=result)
    return result
