import csv
import json
from datetime import timedelta, timezone
from io import StringIO
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr, field_validator

from app.db import execute, many, one
from app.identity.auth import ActorTransaction, PASSWORDS, csrf_guard
from app.security.audit import ACTION_LABELS, audit, audit_target

router = APIRouter(prefix="/api/identity")
Kind = Literal["insurer", "investigator"]
Role = Literal["insurer_staff", "supervisor", "investigator", "finance", "security_auditor"]
SIGNED_IN = ["platform_admin", "insurer_staff", "supervisor", "investigator", "finance", "security_auditor"]
AUDIT_PAGE = 100
AUDIT_EXPORT_LIMIT = 20_000
BEIJING = timezone(timedelta(hours=8))
WRITE = [Depends(csrf_guard)]

ROLE_KINDS = {
    "platform": {"finance", "security_auditor"},
    "insurer": {"insurer_staff", "finance"},
    "investigator": {"supervisor", "investigator", "finance"},
}


class OrganizationForm(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Kind

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, name):
        return name.strip() if isinstance(name, str) else name


class StatusForm(BaseModel):
    active: bool


class OrganizationPatchForm(BaseModel):
    active: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, name):
        return name.strip() if isinstance(name, str) else name


class UserForm(BaseModel):
    login: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,63}$")
    organization_id: UUID
    password: SecretStr = Field(min_length=12, max_length=128)
    roles: set[Role] = Field(min_length=1, max_length=5)


class RolesForm(BaseModel):
    roles: set[Role] = Field(min_length=1, max_length=5)


class PartnershipForm(BaseModel):
    insurer_id: UUID
    investigator_id: UUID


def require(actor: dict, *roles: str):
    if not any(role in actor["roles"] for role in roles):
        raise HTTPException(403, "当前账号无此操作权限。")


def absent(kind: str):
    return HTTPException(404, f"{kind}不存在或当前账号无权查看。")


def deny_change(db, actor, request, action, resource):
    audit(db, actor, request, action, resource, result="denied")
    return JSONResponse(status_code=403, content={"detail": "当前账号无此变更权限。"})


def add_roles(db, user, roles):
    for role in sorted(roles):
        execute(
            db,
            """INSERT INTO identity.user_roles (user_id, organization_id, organization_kind, role)
               VALUES (:id, :org, :kind, :role)""",
            id=user["id"], org=user["organization_id"], kind=user["organization_kind"], role=role,
        )


@router.get("/organizations")
def organizations(transaction: ActorTransaction):
    db, actor = transaction
    # 任意已登录角色可读：行级安全只返回本机构，平台管理员可见全部。
    require(actor, *SIGNED_IN)
    return many(db, "SELECT id, kind, name, active FROM identity.organizations ORDER BY name")


@router.get("/organizations/{organization_id}")
def organization(organization_id: UUID, transaction: ActorTransaction):
    db, _ = transaction
    item = one(db, "SELECT id, kind, name, active FROM identity.organizations WHERE id = :id", id=organization_id)
    if item is None:
        raise absent("机构")
    return item


@router.post("/organizations", status_code=201, dependencies=WRITE)
def add_organization(payload: OrganizationForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    item = one(
        db, """INSERT INTO identity.organizations (kind, name) VALUES (:kind, :name)
               RETURNING id, kind, name, active""", kind=payload.kind, name=payload.name,
    )
    audit(db, actor, request, "organization.create", item["id"], organization=item["id"])
    return item


@router.patch("/organizations/{organization_id}", dependencies=WRITE)
def change_organization(
    organization_id: UUID, payload: OrganizationPatchForm, request: Request, transaction: ActorTransaction,
):
    db, actor = transaction
    require(actor, "platform_admin")
    if payload.active is None and payload.name is None:
        raise HTTPException(422, "请提供需要更新的机构名称或状态。")
    sets, params = [], {"id": organization_id}
    if payload.name is not None:
        sets.append("name = :name")
        params["name"] = payload.name
    if payload.active is not None:
        sets.append("active = :active")
        params["active"] = payload.active
    item = one(
        db, f"""UPDATE identity.organizations SET {", ".join(sets)} WHERE id = :id AND kind <> 'platform'
                RETURNING id, kind, name, active""", **params,
    )
    if item is None:
        raise absent("机构")
    if payload.active is False:
        execute(db, "SELECT auth.revoke_organization_sessions(:id)", id=organization_id)
    action = "organization.status" if payload.active is not None and payload.name is None else "organization.update"
    details = {}
    if payload.active is not None:
        details["active"] = payload.active
    if payload.name is not None:
        details["renamed"] = True
    audit(db, actor, request, action, organization_id,
          organization=organization_id, details=details)
    return item


@router.get("/users")
def users(transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin", "supervisor")
    return many(db, """SELECT u.id, u.organization_id, u.organization_kind, u.login, u.active,
                   coalesce(array_agg(r.role ORDER BY r.role)
                     FILTER (WHERE r.role IS NOT NULL), ARRAY[]::text[]) AS roles
                   FROM identity.users u LEFT JOIN identity.user_roles r ON r.user_id = u.id
                   GROUP BY u.id ORDER BY u.login""")


@router.post("/users", status_code=201, dependencies=WRITE)
def add_user(payload: UserForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin", "supervisor")
    if "platform_admin" not in actor["roles"] and (
        payload.organization_id != actor["organization_id"] or payload.roles != {"investigator"}
    ):
        return deny_change(db, actor, request, "user.create", payload.organization_id)

    org = one(db, "SELECT id, kind, active FROM identity.organizations WHERE id = :id", id=payload.organization_id)
    if org is None or not org["active"]:
        raise absent("有效机构")
    if not payload.roles <= ROLE_KINDS[org["kind"]]:
        raise HTTPException(422, "所选角色不适用于该机构。")
    user = one(
        db, """INSERT INTO identity.users (organization_id, organization_kind, login)
               VALUES (:org, :kind, :login) RETURNING id, organization_id, organization_kind, login, active""",
        org=org["id"], kind=org["kind"], login=payload.login,
    )
    add_roles(db, user, payload.roles)
    execute(db, "SELECT auth.store_initial_credential(:id, :hash)",
            id=user["id"], hash=PASSWORDS.hash(payload.password.get_secret_value()))
    audit(db, actor, request, "user.create", user["id"],
          organization=org["id"], details={"roles": sorted(payload.roles)})
    return {**user, "roles": sorted(payload.roles)}


def locked_user(db, user_id):
    user = one(db, """SELECT id, organization_id, organization_kind, login, active
                   FROM identity.users WHERE id = :id FOR UPDATE""", id=user_id)
    if user is None:
        raise absent("账号")
    user["roles"] = [
        row["role"] for row in many(db, "SELECT role FROM identity.user_roles WHERE user_id = :id ORDER BY role", id=user_id)
    ]
    return user


@router.patch("/users/{user_id}", dependencies=WRITE)
def change_user(user_id: UUID, payload: StatusForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin", "supervisor")
    user = locked_user(db, user_id)
    if user_id == actor["id"] or "platform_admin" in user["roles"] or (
        "platform_admin" not in actor["roles"] and user["roles"] != ["investigator"]
    ):
        return deny_change(db, actor, request, "user.status", user_id)
    execute(db, "UPDATE identity.users SET active = :active WHERE id = :id", active=payload.active, id=user_id)
    if not payload.active:
        execute(db, "SELECT auth.revoke_user_sessions(:id)", id=user_id)
    audit(db, actor, request, "user.status", user_id,
          organization=user["organization_id"], details={"active": payload.active})
    return {**user, "active": payload.active}


@router.put("/users/{user_id}/roles", dependencies=WRITE)
def change_roles(user_id: UUID, payload: RolesForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    if user_id == actor["id"]:
        return deny_change(db, actor, request, "user.roles", user_id)
    user = locked_user(db, user_id)
    if "platform_admin" in user["roles"]:
        return deny_change(db, actor, request, "user.roles", user_id)
    if not payload.roles <= ROLE_KINDS[user["organization_kind"]]:
        raise HTTPException(422, "所选角色不适用于该机构。")
    execute(db, "DELETE FROM identity.user_roles WHERE user_id = :id", id=user_id)
    add_roles(db, user, payload.roles)
    execute(db, "SELECT auth.revoke_user_sessions(:id)", id=user_id)
    audit(db, actor, request, "user.roles", user_id, organization=user["organization_id"],
          details={"previous": user["roles"], "roles": sorted(payload.roles)})
    return {**user, "roles": sorted(payload.roles)}


@router.get("/partnerships")
def partnerships(transaction: ActorTransaction):
    db, actor = transaction
    # 任意已登录角色可读：行级安全返回本机构的有效合作，平台管理员可见全部。
    require(actor, *SIGNED_IN)
    return many(db, "SELECT id, insurer_id, investigator_id, active FROM identity.partnerships ORDER BY id")


@router.post("/partnerships", status_code=201, dependencies=WRITE)
def add_partnership(payload: PartnershipForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    for resource, kind in ((payload.insurer_id, "insurer"), (payload.investigator_id, "investigator")):
        org = one(db, "SELECT id FROM identity.organizations WHERE id = :id AND kind = :kind AND active",
                  id=resource, kind=kind)
        if org is None:
            raise absent("有效合作机构")
    item = one(
        db, """INSERT INTO identity.partnerships (insurer_id, investigator_id)
               VALUES (:insurer, :investigator) RETURNING id, insurer_id, investigator_id, active""",
        insurer=payload.insurer_id, investigator=payload.investigator_id,
    )
    audit(db, actor, request, "partnership.create", item["id"], organization=item["insurer_id"])
    return item


@router.patch("/partnerships/{partnership_id}", dependencies=WRITE)
def change_partnership(
    partnership_id: UUID, payload: StatusForm, request: Request, transaction: ActorTransaction,
):
    db, actor = transaction
    require(actor, "platform_admin")
    item = one(
        db, """UPDATE identity.partnerships p SET active = :active
               WHERE p.id = :id AND (NOT :active OR (
                   EXISTS (SELECT 1 FROM identity.organizations WHERE id = p.insurer_id AND active)
                   AND EXISTS (SELECT 1 FROM identity.organizations WHERE id = p.investigator_id AND active)
               ))
               RETURNING id, insurer_id, investigator_id, active""",
        active=payload.active, id=partnership_id,
    )
    if item is None:
        raise absent("可变更的合作关系")
    audit(db, actor, request, "partnership.status", partnership_id,
          organization=item["insurer_id"], details={"active": payload.active})
    return item


def audit_filters(result: str | None, action: str | None, actor_id: UUID | None) -> dict:
    return {"result": result, "action": action, "actor": actor_id}


@router.get("/audit")
def audit_events(
    transaction: ActorTransaction, response: Response, result: Literal["success", "denied"] | None = None,
    action: str | None = Query(default=None, min_length=1, max_length=100),
    actor_id: UUID | None = None, offset: int = Query(0, ge=0),
):
    db, actor = transaction
    require(actor, "security_auditor")
    # 名称与对象由定义者权限的函数拼好；筛选总数随首行返回，空页时按 0 计。
    rows = many(db, "SELECT * FROM identity.audit_overview(:result, :action, :actor, :offset, :limit)",
                **audit_filters(result, action, actor_id), offset=offset, limit=AUDIT_PAGE)
    response.headers["X-Total-Count"] = str(rows[0]["total"] if rows else 0)
    for row in rows:
        row["resource_label"] = audit_target(row) or None
    return [{key: value for key, value in row.items() if key != "total"} for row in rows]


@router.get("/audit/facets")
def audit_facets(transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "security_auditor")
    facets = execute(db, "SELECT identity.audit_facets()").scalar_one()
    actions = facets.get("actions") or []
    return {
        "actions": [{"action": action, "label": ACTION_LABELS.get(action, action)} for action in actions],
        "actors": facets.get("actors") or [],
    }


@router.post("/audit/export", dependencies=WRITE)
def export_audit(request: Request, transaction: ActorTransaction,
                 result: Literal["success", "denied"] | None = None,
                 action: str | None = Query(default=None, min_length=1, max_length=100),
                 actor_id: UUID | None = None):
    db, actor = transaction
    require(actor, "security_auditor")
    rows = many(db, "SELECT * FROM identity.audit_overview(:result, :action, :actor, 0, :limit)",
                **audit_filters(result, action, actor_id), limit=AUDIT_EXPORT_LIMIT)
    output = StringIO(newline="")
    out = csv.writer(output)
    out.writerow(["发生时间（北京时间）", "操作者账号", "所属机构", "审计动作", "动作代码", "对象", "执行结果",
                  "来源 IP", "请求追踪 ID", "详情"])
    for row in rows:
        out.writerow([
            row["occurred_at"].astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S"), row["actor_login"] or "",
            row["organization_name"] or "", ACTION_LABELS.get(row["action"], row["action"]), row["action"],
            audit_target(row), "已执行" if row["result"] == "success" else "拒绝拦截",
            row["source_ip"] or "", row["request_id"], json.dumps(row["details"], ensure_ascii=False),
        ])
    audit(db, actor, request, "audit.export", actor["organization_id"], details={
        "rows": len(rows), "truncated": len(rows) >= AUDIT_EXPORT_LIMIT,
        "result": result, "action": action, "actor_id": str(actor_id) if actor_id else None,
    })
    return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="security-audit.csv"'})
