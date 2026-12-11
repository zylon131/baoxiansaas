import json
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import AwareDatetime, Field

from app.db import execute, many, one
from app.identity.auth import ActorTransaction
from app.identity.manage import WRITE, absent, require
from app.security.audit import LIST_RESOURCE, audit
from app.work.catalog import Trimmed, active_hospital, fields, investigator

router = APIRouter(prefix="/api/work/tasks")
TaskType = Literal["initial", "follow_up", "discharge"]
TaskStatus = Literal["draft", "pending_dispatch", "in_progress", "pending_review",
                     "rework", "completed", "ended", "cancelled"]
TASK_FIELDS = ("department", "contact", "instructions", "notes")
TERMINAL = {"completed", "ended", "cancelled"}
ASSIGNED_ACTIVE = ("in_progress", "pending_review", "rework")
READ = ("insurer_staff", "platform_admin", "supervisor", "investigator")
SUMMARY = "id, task_number, status, task_type, due_at, published_at"


class TaskForm(Trimmed):
    case_id: UUID
    injured_id: UUID
    hospital_id: UUID
    investigator_org_id: UUID
    task_type: TaskType
    due_at: AwareDatetime
    department: str | None = Field(default=None, max_length=100)
    contact: str | None = Field(default=None, max_length=200)
    instructions: str = Field(min_length=1, max_length=2000)
    notes: str | None = Field(default=None, max_length=1000)


class PublishForm(Trimmed):
    confirm_duplicate: bool = False


class AssignForm(Trimmed):
    investigator_id: UUID


class CancelForm(Trimmed):
    reason: str = Field(min_length=1, max_length=500)


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def limited_view(item: dict, roles: list[str]) -> dict:
    view = {key: item[key] for key in SUMMARY.split(", ")}
    view["overdue"] = item["status"] not in TERMINAL and item["due_at"] < datetime.now(timezone.utc)
    if "insurer_staff" in roles:
        view.update({key: item[key] for key in ("case_id", "injured_id", "hospital_id", "investigator_org_id", "assignee_id")})
        if "case_number" in item and item["case_number"] is not None:
            view["case_number"] = item["case_number"]
    elif "supervisor" in roles or "investigator" in roles:
        view["hospital_id"] = item["hospital_id"]
        if "supervisor" in roles:
            view["assignee_id"] = item["assignee_id"]
    return view


PAGE = 100
ACTIVE_STATUSES = ("draft", "pending_dispatch", "in_progress", "rework")
TERMINAL_SQL = "('" + "', '".join(sorted(TERMINAL)) + "')"
ACTIVE_SQL = "('" + "', '".join(ACTIVE_STATUSES) + "')"
View = Literal["focus", "active", "done", "overdue"]


def view_clause(view: View, roles: list[str]) -> str:
    """KPI 卡片对应的服务端筛选，口径与界面角色优先级一致：保险公司 > 调查主管 > 平台。"""
    if view == "overdue":
        return f"t.status NOT IN {TERMINAL_SQL} AND t.due_at < now()"
    insurer, supervisor = "insurer_staff" in roles, "supervisor" in roles and "platform_admin" not in roles
    if view == "focus":
        if insurer:
            return "t.status = 'pending_review'"
        if supervisor:
            return "t.status = 'pending_dispatch'"
        return f"t.status NOT IN {TERMINAL_SQL}"
    if view == "active":
        if insurer:
            return f"t.status IN {ACTIVE_SQL}"
        if supervisor:
            return "t.status = 'in_progress'"
        return f"t.status NOT IN {TERMINAL_SQL}"
    if supervisor:
        return "t.status = 'rework'"
    return "t.status = 'completed'"


def locked_task(db, task_id):
    item = one(db, """SELECT id, task_number, insurer_id, case_id, injured_id, hospital_id,
                             investigator_org_id, assignee_id, task_type, status, due_at, published_at
                      FROM work.tasks WHERE id = :id FOR UPDATE""", id=task_id)
    if item is None:
        raise absent("任务")
    return item


def history(db, actor, request, task_id, action, previous, status):
    execute(db, """INSERT INTO work.task_history (task_id, actor_id, action, previous_status, status)
                   VALUES (:task, :actor, :action, :previous, :status)""",
            task=task_id, actor=actor["id"], action=action, previous=previous, status=status)
    audit(db, actor, request, "task." + action, task_id,
          details={"previous_status": previous, "status": status})


def eligible_partner(db, company):
    if not execute(db, "SELECT work.lock_partnership(:org)", org=company).scalar_one():
        raise HTTPException(409, "合作关系或合作机构已停用，请重新选择。")


def protected_draft(db, actor, request, task_id, payload):
    active_hospital(db, payload.hospital_id, lock=True)
    eligible_partner(db, payload.investigator_org_id)
    return json.dumps(fields(request).seal(actor["organization_id"], task_id, "task",
                                          payload.model_dump(include=set(TASK_FIELDS))))


LIST_FROM = """FROM work.tasks t LEFT JOIN work.cases c ON c.id = t.case_id"""


def add_injured_names(db, request, actor, items, *, mine):
    """列表上的伤员全名（不脱敏，龙哥 2026-12-03 决定）：保险公司读本机构伤员记录；调查员只读派给本人且在途的任务，
    与任务详情同一口径。每次请求记一条审计，不逐行记。读不出姓名时整页按敏感数据不可用处理。"""
    ids = [item["id"] for item in items]
    if mine:
        rows = many(db, """SELECT t.id AS task_id, c.injured_id, c.insurer_id, c.sealed_fields
                           FROM work.tasks t LEFT JOIN LATERAL work.assigned_contact(t.id) c ON true
                           WHERE t.id = ANY(:ids)""", ids=ids)
    else:
        rows = many(db, """SELECT t.id AS task_id, i.id AS injured_id, i.insurer_id, i.sealed_fields
                           FROM work.tasks t JOIN work.injured i ON i.id = t.injured_id
                           WHERE t.id = ANY(:ids)""", ids=ids)
    if not rows:
        return
    crypto = fields(request)
    names = {}
    for row in rows:
        name = crypto.open(row["insurer_id"], row["injured_id"], "injury", row["sealed_fields"], ("name",)).get("name")
        if name:
            names[row["task_id"]] = name
    for item in items:
        if item["id"] in names:
            item["injured_name"] = names[item["id"]]
    if names:
        audit(db, actor, request, "task.list_names", LIST_RESOURCE,
              details={"count": len(names), "scope": "mine" if mine else "insurer"})


@router.get("")
def tasks(request: Request, transaction: ActorTransaction, response: Response, number: str | None = None,
          status: TaskStatus | None = None, mine: bool = False, view: View | None = None,
          case_id: UUID | None = None, offset: int = Query(0, ge=0)):
    db, actor = transaction
    require(actor, *READ)
    filters, params = [], {}
    if mine:
        require(actor, "investigator")
        filters.append("t.assignee_id = :actor AND t.investigator_org_id = :org AND t.status = ANY(:active)")
        params.update(actor=actor["id"], org=actor["organization_id"], active=list(ASSIGNED_ACTIVE))
    if status:
        filters.append("t.status = :status")
        params["status"] = status
    if view:
        filters.append(view_clause(view, actor["roles"]))
    if case_id:
        require(actor, "insurer_staff")
        filters.append("t.case_id = :case")
        params["case"] = case_id
    # 龙哥 2026-12-11：保险公司按案件内部编号、伤员姓名或任务编号查。案件编号与任务号是明文，SQL 直接命中；
    # 伤员姓名加密存储，取本机构候选行解密后在应用内比对（量级为保险公司自己的数据，生产级检索按二期
    # 方案的机构域索引实现）。主管与平台仍只按任务编号查。
    number_term = (number or "").strip()
    insurer_name_search = bool(number_term) and "insurer_staff" in actor["roles"] and not mine
    number_clause = ""
    if number_term:
        like = f"%{escape_like(number_term)}%"
        if insurer_name_search:
            number_clause = r"(t.task_number ILIKE :number ESCAPE '\' OR c.case_number ILIKE :number ESCAPE '\')"
        else:
            number_clause = r"t.task_number ILIKE :number ESCAPE '\'"
        params["number"] = like
    where = "WHERE " + " AND ".join(filters) if filters else ""
    if number_clause:
        sql_where = f"{where} AND {number_clause}" if where else f"WHERE {number_clause}"
    else:
        sql_where = where
    summary_cols = ", ".join(f"t.{col}" for col in SUMMARY.split(", "))
    select = (f"SELECT {summary_cols}, t.case_id, t.injured_id, t.hospital_id, t.investigator_org_id, "
              f"t.assignee_id, c.case_number {LIST_FROM} {{scope}} ORDER BY t.created_at DESC, t.id{{page}}")

    if insurer_name_search:
        # 候选行 = 其余筛选（不含编号条件）下的本机构全部任务；解密姓名后，编号与姓名都在应用内比对，
        # 内存分页。解密失败照旧 503，不做半截结果。
        candidates = many(db, select.format(scope=where, page=""), **params)
        sealed_rows = many(db, """SELECT i.id AS injured_id, i.insurer_id, i.sealed_fields
                                  FROM work.injured i WHERE i.id = ANY(:ids)""",
                           ids=[row["injured_id"] for row in candidates]) if candidates else []
        crypto = fields(request)
        names = {}
        for sealed in sealed_rows:
            name = crypto.open(sealed["insurer_id"], sealed["injured_id"], "injury", sealed["sealed_fields"], ("name",)).get("name")
            if name:
                names[sealed["injured_id"]] = name
        term = number_term.lower()
        matched = [row for row in candidates
                   if term in row["task_number"].lower()
                   or term in (row["case_number"] or "").lower()
                   or term in names.get(row["injured_id"], "").lower()]
        if names:
            audit(db, actor, request, "task.list_names", LIST_RESOURCE,
                  details={"count": len(names), "scope": "insurer_search"})
        response.headers["X-Total-Count"] = str(len(matched))
        items = [limited_view(item, actor["roles"]) for item in matched[offset:offset + PAGE]]
        for item in items:
            if item["injured_id"] in names:
                item["injured_name"] = names[item["injured_id"]]
        return items

    full_where = sql_where

    response.headers["X-Total-Count"] = str(
        execute(db, f"SELECT count(*) {LIST_FROM} {full_where}", **params).scalar_one()
    )
    rows = many(db, select.format(scope=full_where, page=f" LIMIT {PAGE} OFFSET :offset"),
                offset=offset, **params)
    items = [limited_view(item, actor["roles"]) for item in rows]
    if items and ("insurer_staff" in actor["roles"] or mine):
        add_injured_names(db, request, actor, items, mine=mine)
    return items


@router.get("/stats")
def task_stats(transaction: ActorTransaction):
    """KPI 卡片的口径：不随列表搜索与筛选变化，行级安全保证只统计当前账号可见的任务。

    active 为全部未终结任务（含待审核）；保险公司“在途 / 草稿”卡片显示 active 减去待审核，
    与 view=active 的筛选条件 ACTIVE_STATUSES 对应。
    """
    db, actor = transaction
    require(actor, *READ)
    return one(db, f"""SELECT count(*) AS total,
                             count(*) FILTER (WHERE status = 'pending_review') AS pending_review,
                             count(*) FILTER (WHERE status = 'pending_dispatch') AS pending_dispatch,
                             count(*) FILTER (WHERE status = 'in_progress') AS in_progress,
                             count(*) FILTER (WHERE status = 'rework') AS rework,
                             count(*) FILTER (WHERE status = 'completed') AS completed,
                             count(*) FILTER (WHERE status NOT IN {TERMINAL_SQL}) AS active,
                             count(*) FILTER (WHERE status NOT IN {TERMINAL_SQL} AND due_at < now()) AS overdue
                      FROM work.tasks t""")


@router.get("/{task_id}")
def task_detail(task_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, *READ)
    summary_cols = ", ".join(f"t.{col}" for col in SUMMARY.split(", "))
    item = one(db, f"""SELECT {summary_cols}, t.insurer_id, t.case_id, t.injured_id, t.hospital_id,
                              t.investigator_org_id, t.assignee_id, c.case_number
                      FROM work.tasks t LEFT JOIN work.cases c ON c.id = t.case_id
                      WHERE t.id = :id""", id=task_id)
    if item is None:
        raise absent("任务")

    result = limited_view(item, actor["roles"])
    if "supervisor" in actor["roles"]:
        result["can_read_report"] = execute(db, "SELECT reports.can_read_supervisor(:task)", task=task_id).scalar_one()
    assigned_investigator = ("investigator" in actor["roles"] and item["assignee_id"] == actor["id"]
                             and item["investigator_org_id"] == actor["organization_id"]
                             and item["status"] in ASSIGNED_ACTIVE)
    # 主管派单前要看“要查什么”：本机构的已发布任务对主管开放调查要求一项（行级安全已限定本机构）。
    dispatching_supervisor = "supervisor" in actor["roles"] and "platform_admin" not in actor["roles"]
    if "insurer_staff" in actor["roles"] or assigned_investigator or dispatching_supervisor:
        # Apply row policies again when selecting sensitive fields.
        data = one(db, "SELECT sealed_fields, cancellation FROM work.tasks WHERE id = :id", id=task_id)
        if data is None:
            raise absent("任务")
        crypto = fields(request)
        if "insurer_staff" in actor["roles"]:
            allowed = TASK_FIELDS
        elif assigned_investigator:
            allowed = ("department", "contact", "instructions")
        else:
            # 科室、联系方式、保险内部备注仍不向主管开放。
            allowed = ("instructions",)
        result.update(crypto.open(item["insurer_id"], task_id, "task", data["sealed_fields"], allowed))
        if "insurer_staff" in actor["roles"] and data["cancellation"] is not None:
            result.update(crypto.open(item["insurer_id"], task_id, "task_cancel", data["cancellation"], ("reason",)))
        if assigned_investigator:
            contact = one(db, "SELECT * FROM work.assigned_contact(:id)", id=task_id)
            if contact is None:
                raise absent("任务")
            result["injured_contact"] = crypto.open(contact["insurer_id"], contact["injured_id"], "injury",
                                                   contact["sealed_fields"], ("name", "phone"))
        audit(db, actor, request, "task.read_sensitive", task_id)

    if "investigator" not in actor["roles"] or "supervisor" in actor["roles"]:
        result["history"] = many(db, """SELECT action, previous_status, status, created_at
                                        FROM work.task_history WHERE task_id = :task ORDER BY created_at, id""", task=task_id)
    return result


@router.post("", status_code=201, dependencies=WRITE)
def create_task(payload: TaskForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    if not one(db, "SELECT id FROM work.injured WHERE id = :id AND case_id = :case",
               id=payload.injured_id, case=payload.case_id):
        raise absent("对应案件的伤员记录")
    task_id = uuid4()
    sealed = protected_draft(db, actor, request, task_id, payload)
    item = one(db, f"""INSERT INTO work.tasks
                          (id, insurer_id, case_id, injured_id, hospital_id, investigator_org_id, task_type, due_at, sealed_fields)
                      VALUES (:id, :org, :case_id, :injured_id, :hospital_id, :investigator_org_id,
                              :task_type, :due_at, CAST(:sealed AS jsonb))
                      RETURNING {SUMMARY}, case_id, injured_id, hospital_id, investigator_org_id, assignee_id""",
               id=task_id, org=actor["organization_id"], sealed=sealed,
               **payload.model_dump(exclude=set(TASK_FIELDS)))
    history(db, actor, request, task_id, "create", None, "draft")
    return limited_view(item, actor["roles"])


@router.put("/{task_id}", dependencies=WRITE)
def edit_task(task_id: UUID, payload: TaskForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    task = locked_task(db, task_id)
    if task["status"] != "draft":
        raise HTTPException(409, "只有草稿可以编辑。")
    if (payload.case_id, payload.injured_id) != (task["case_id"], task["injured_id"]):
        raise HTTPException(409, "请在对应案件与伤员下新建任务。")
    sealed = protected_draft(db, actor, request, task_id, payload)
    item = one(db, f"""UPDATE work.tasks SET hospital_id = :hospital_id, investigator_org_id = :investigator_org_id,
                        task_type = :task_type, due_at = :due_at, sealed_fields = CAST(:sealed AS jsonb)
                      WHERE id = :id
                      RETURNING {SUMMARY}, case_id, injured_id, hospital_id, investigator_org_id, assignee_id""",
               id=task_id, sealed=sealed, hospital_id=payload.hospital_id,
               investigator_org_id=payload.investigator_org_id, task_type=payload.task_type, due_at=payload.due_at)
    history(db, actor, request, task_id, "edit", "draft", "draft")
    return limited_view(item, actor["roles"])


@router.post("/{task_id}/publish", dependencies=WRITE)
def publish(task_id: UUID, payload: PublishForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    task = locked_task(db, task_id)
    if task["status"] == "pending_dispatch":
        return limited_view(task, actor["roles"])
    if task["status"] != "draft":
        raise HTTPException(409, "只有草稿可以发布。")
    active_hospital(db, task["hospital_id"], lock=True)
    eligible_partner(db, task["investigator_org_id"])
    execute(db, "SELECT id FROM work.injured WHERE id = :id FOR UPDATE", id=task["injured_id"])
    if not payload.confirm_duplicate and one(db, """SELECT id FROM work.tasks
        WHERE injured_id = :injured AND hospital_id = :hospital AND task_type = :kind
          AND status IN ('pending_dispatch', 'in_progress', 'pending_review', 'rework') LIMIT 1""",
        injured=task["injured_id"], hospital=task["hospital_id"], kind=task["task_type"]):
        raise HTTPException(409, {"code": "duplicate_task", "message": "同一伤员已有符合条件的在途任务，请确认另行发布。"})
    quote = one(db, "SELECT * FROM work.publish_prices(:company, :kind)",
                company=task["investigator_org_id"], kind=task["task_type"])
    if quote is None:
        raise HTTPException(409, "当前调查类型缺少委托价或服务价，请补齐价格配置。")
    changed = one(db, """UPDATE work.tasks SET status = 'pending_dispatch', published_at = now(),
                         insurance_cents = :insurance_cents, service_cents = :service_cents
                         WHERE id = :id RETURNING status, published_at""", id=task_id, **quote)
    history(db, actor, request, task_id, "publish", "draft", "pending_dispatch")
    return limited_view({**task, **changed}, actor["roles"])


@router.post("/{task_id}/assign", dependencies=WRITE)
def assign(task_id: UUID, payload: AssignForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "supervisor")
    task = locked_task(db, task_id)
    status = task["status"]
    if status not in {"pending_dispatch", "in_progress", "rework"}:
        raise HTTPException(409, "任务当前状态不允许派单或转派。")
    if task["investigator_org_id"] != actor["organization_id"]:
        raise absent("任务")
    if status != "pending_dispatch" and task["assignee_id"] == payload.investigator_id:
        return limited_view(task, actor["roles"])
    investigator(db, actor["organization_id"], payload.investigator_id)
    cents = execute(db, "SELECT work.investigator_rate(:user, :kind)",
                    user=payload.investigator_id, kind=task["task_type"]).scalar_one()
    if cents is None:
        raise HTTPException(409, "调查员缺少当前调查类型的标准报酬，请补齐价格配置。")
    execute(db, """INSERT INTO work.task_assignments
                     (task_id, organization_id, ordinal, investigator_id, assigned_by, reward_cents)
                   SELECT :task, :org, coalesce(max(ordinal), 0) + 1, :user, :actor, :cents
                   FROM work.task_assignments WHERE task_id = :task""",
            task=task_id, org=actor["organization_id"], user=payload.investigator_id, actor=actor["id"], cents=cents)
    updated_status = "in_progress" if status == "pending_dispatch" else status
    execute(db, "UPDATE work.tasks SET status = :status, assignee_id = :user WHERE id = :id",
            id=task_id, status=updated_status, user=payload.investigator_id)
    history(db, actor, request, task_id, "assign" if status == "pending_dispatch" else "reassign", status, updated_status)
    return limited_view({**task, "status": updated_status, "assignee_id": payload.investigator_id}, actor["roles"])


@router.post("/{task_id}/cancel", dependencies=WRITE)
def cancel(task_id: UUID, payload: CancelForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    task = locked_task(db, task_id)
    if task["status"] == "cancelled":
        return limited_view(task, actor["roles"])
    if task["status"] in TERMINAL:
        raise HTTPException(409, "已结束的任务无法取消。")
    sealed = fields(request).seal(actor["organization_id"], task_id, "task_cancel", {"reason": payload.reason})
    execute(db, """UPDATE work.tasks SET status = 'cancelled', cancellation = CAST(:sealed AS jsonb)
                   WHERE id = :id""", id=task_id, sealed=json.dumps(sealed))
    history(db, actor, request, task_id, "cancel", task["status"], "cancelled")
    return limited_view({**task, "status": "cancelled"}, actor["roles"])
