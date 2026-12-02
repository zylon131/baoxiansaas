import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.db import many
from app.identity.auth import ActorTransaction
from app.identity.manage import WRITE
from app.security.audit import audit
from app.work.tasks import TaskType

router = APIRouter(prefix="/api/billing/fees")
LOCAL_ZONE = ZoneInfo("Asia/Shanghai")
MAX_ROWS = 10_000
AMOUNTS = {
    "insurance_cents": "委托费",
    "service_cents": "服务费",
    "reward_cents": "调查员报酬",
    "margin_cents": "服务差额",
}
TASK_LABELS = {"initial": "首次", "follow_up": "跟进", "discharge": "出院"}


def billing_scope(actor):
    roles, kind = actor["roles"], actor["organization_kind"]
    if "finance" in roles and kind == "platform":
        return "TRUE", ("insurance_cents", "service_cents", "margin_cents"), True
    if "platform_admin" in roles:
        return "TRUE", (), False
    if kind == "insurer" and ("finance" in roles or "insurer_staff" in roles):
        return "f.insurer_id = :org", ("insurance_cents",), True
    if kind == "investigator" and ("finance" in roles or "supervisor" in roles):
        return "f.investigator_org_id = :org", ("service_cents", "reward_cents"), True
    if "investigator" in roles:
        return "f.investigator_id = :actor AND f.investigator_org_id = :org", ("reward_cents",), False
    raise HTTPException(403, "当前账号无费用查询权限。")


def fee_filters(start: date, end: date, task_type: TaskType | None = None, organization_id: UUID | None = None):
    if end < start or end == date.max:
        raise HTTPException(422, "请选择有效的费用起止日期。")
    return {
        "start": datetime.combine(start, time.min, LOCAL_ZONE),
        "end": datetime.combine(end + timedelta(days=1), time.min, LOCAL_ZONE),
        "type": task_type, "filter_org": organization_id,
    }


Filters = Annotated[dict, Depends(fee_filters)]


def fee_rows(db, actor, filters, export=False):
    scope, amounts, can_export = billing_scope(actor)
    if export and not can_export:
        raise HTTPException(403, "当前账号无费用导出权限。")
    if scope != "TRUE" and filters["filter_org"] not in (None, actor["organization_id"]):
        return [], amounts, can_export
    columns = ["f.task_id", "f.task_type", "f.completed_at"]
    for amount in amounts:
        if amount == "margin_cents":
            columns.append("f.insurance_cents - f.service_cents AS margin_cents")
        else:
            columns.append(f"f.{amount}")
    if scope == "TRUE":
        columns.extend(["f.insurer_id", "f.investigator_org_id"])
    rows = many(
        db, f"""SELECT {", ".join(columns)} FROM billing.normal_fees f
                 WHERE {scope} AND f.completed_at >= :start AND f.completed_at < :end
                 AND (CAST(:type AS text) IS NULL OR f.task_type = :type)
                 AND (CAST(:filter_org AS uuid) IS NULL OR :filter_org IN (f.insurer_id, f.investigator_org_id))
                 ORDER BY f.completed_at DESC, f.task_id LIMIT :limit""",
        **filters, org=actor["organization_id"], actor=actor["id"], limit=MAX_ROWS + 1,
    )
    if len(rows) > MAX_ROWS:
        raise HTTPException(422, "结果超过 10000 条，请缩小查询日期范围。")
    return rows, amounts, can_export


def reportable(row):
    return {"task_number": "T-" + row["task_id"].hex,
            **{key: value for key, value in row.items() if key != "task_id"}}


@router.get("")
def fees(filters: Filters, transaction: ActorTransaction):
    db, actor = transaction
    rows, amounts, can_export = fee_rows(db, actor, filters)
    summary = {}
    totals = {amount: 0 for amount in amounts}
    for row in rows:
        group = summary.setdefault(row["task_type"], {"count": 0, **dict.fromkeys(amounts, 0)})
        group["count"] += 1
        for amount in amounts:
            group[amount] += row[amount]
            totals[amount] += row[amount]
    return {"count": len(rows), "totals": totals, "by_type": summary, "amount_columns": amounts,
            "can_export": can_export, "rows": [reportable(row) for row in rows] if amounts else []}


@router.get("/organizations")
def organizations(transaction: ActorTransaction):
    db, actor = transaction
    billing_scope(actor)
    return many(db, "SELECT * FROM billing.financial_orgs()")


def format_yuan(cents: int) -> str:
    return f"{Decimal(cents) / Decimal(100):.2f}"


@router.post("/export", dependencies=WRITE)
def export_fees(filters: Filters, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    rows, amounts, _ = fee_rows(db, actor, filters, export=True)
    include_orgs = actor["organization_kind"] == "platform"
    org_names = (
        {item["id"]: item["name"] for item in many(db, "SELECT * FROM billing.financial_orgs()")}
        if include_orgs else {}
    )
    output = StringIO(newline="")
    out = csv.writer(output)
    org_headers = ["保险机构", "调查机构"] if include_orgs else []
    out.writerow(["任务编号", "调查类型", "审核完成时间（北京时间）", *org_headers,
                  *(AMOUNTS[key] + "（元）" for key in amounts)])
    for row in rows:
        item = reportable(row)
        orgs = (
            [org_names.get(row["insurer_id"], str(row["insurer_id"])),
             org_names.get(row["investigator_org_id"], str(row["investigator_org_id"]))]
            if include_orgs else []
        )
        out.writerow([item["task_number"], TASK_LABELS[row["task_type"]],
                      row["completed_at"].astimezone(LOCAL_ZONE).strftime("%Y-%m-%d %H:%M"),
                      *orgs, *(format_yuan(row[amount]) for amount in amounts)])
    audit(db, actor, request.state.request_id, "billing.export", actor["organization_id"],
          details={"rows": len(rows), "start": filters["start"].date().isoformat(),
                   "end": (filters["end"] - timedelta(days=1)).date().isoformat(),
                   "task_type": filters["type"], "organization_id": str(filters["filter_org"]) if filters["filter_org"] else None})
    return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="investigation-fees.csv"'})
