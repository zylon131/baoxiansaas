import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app.db import execute, many, one
from app.identity.auth import ActorTransaction
from app.identity.manage import WRITE, absent, require
from app.security.audit import audit
from app.work.catalog import Trimmed, fields
from app.work.tasks import history, locked_task

router = APIRouter(prefix="/api/reports/tasks")
MAX_REPORT_BYTES = 200 * 1024 * 1024
AttachmentOutcome = Literal["all", "partial", "unavailable"]
ReviewDecision = Literal["approve", "reject", "close_unavailable"]


class SubmitForm(Trimmed):
    outcome: AttachmentOutcome
    description: str = Field(min_length=1, max_length=2000)
    attachment_ids: list[UUID] = Field(default_factory=list)


class ReviewForm(Trimmed):
    version_id: UUID
    decision: ReviewDecision
    reason: str | None = Field(default=None, max_length=1000)


def ready_files(db, task_id, uploader_id, ids):
    rows = many(db, """SELECT id, byte_size FROM reports.attachments WHERE task_id = :task AND uploaded_by = :user
                       AND status = 'ready' AND NOT discarded AND id = ANY(:ids)""", task=task_id, user=uploader_id, ids=ids)
    if len(rows) != len(ids):
        raise HTTPException(409, "附件尚未就绪，请检查附件状态。")
    if sum(row["byte_size"] for row in rows) > MAX_REPORT_BYTES:
        raise HTTPException(422, "报告附件总大小超过限制。")


def readable_task(db, task_id):
    if not one(db, "SELECT id FROM work.tasks WHERE id = :id", id=task_id):
        raise absent("任务")


def require_report_reader(db, actor, task_id):
    require(actor, "insurer_staff", "investigator", "supervisor")
    if not {"insurer_staff", "investigator"}.intersection(actor["roles"]) and not execute(
        db, "SELECT reports.can_read_supervisor(:task)", task=task_id,
    ).scalar_one():
        raise HTTPException(403, "当前账号无报告查看权限。")


@router.get("/{task_id}")
def versions(task_id: UUID, transaction: ActorTransaction):
    db, actor = transaction
    require_report_reader(db, actor, task_id)
    readable_task(db, task_id)
    return many(
        db, """SELECT v.id, v.version_no, v.outcome, v.created_at, r.decision
               FROM reports.versions v LEFT JOIN reports.reviews r ON r.version_id = v.id
               WHERE v.task_id = :task ORDER BY v.version_no DESC""", task=task_id,
    )


@router.get("/{task_id}/versions/{version_id}")
def detail(task_id: UUID, version_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require_report_reader(db, actor, task_id)
    readable_task(db, task_id)
    item = one(
        db, """SELECT v.id, v.version_no, v.outcome, v.created_at, v.insurer_id, v.sealed_fields, r.decision, r.reason
               FROM reports.versions v LEFT JOIN reports.reviews r ON r.version_id = v.id
               WHERE v.task_id = :task AND v.id = :id""", task=task_id, id=version_id,
    )
    if item is None:
        raise absent("报告")
    crypto = fields(request)
    insurer_id = item.pop("insurer_id")
    protected = item.pop("sealed_fields")
    reason = item.pop("reason")
    item.update(crypto.open(insurer_id, version_id, "report", protected, ("description",)))
    if reason is not None:
        item.update(crypto.open(insurer_id, version_id, "review", reason, ("reason",)))
    item["attachments"] = many(
        db, """SELECT a.id, a.media_type, a.byte_size, a.page_count FROM reports.version_files f
               JOIN reports.attachments a ON a.id = f.attachment_id
               WHERE f.version_id = :id ORDER BY a.created_at, a.id""", id=version_id,
    )
    item["can_download"] = execute(db, "SELECT reports.can_download(:task)", task=task_id).scalar_one()
    audit(db, actor, request.state.request_id, "report.read", version_id)
    return item


def prefill_draft(db, request, actor, task):
    """驳回重查后把上一版的获取情况与说明带入新草稿，调查员只需补充修改。"""
    latest = one(db, """SELECT id, outcome, sealed_fields FROM reports.versions
                        WHERE task_id = :task AND author_id = :actor ORDER BY version_no DESC LIMIT 1""",
                task=task["id"], actor=actor["id"])
    if latest is None:
        return
    crypto = fields(request)
    opened = crypto.open(task["insurer_id"], latest["id"], "report", latest["sealed_fields"], ("description",))
    envelope = crypto.seal(task["insurer_id"], task["id"], "report-draft-" + str(actor["id"]),
                           {"description": opened.get("description", "")})
    execute(db, """INSERT INTO reports.drafts (task_id, insurer_id, author_id, outcome, sealed_fields)
                   VALUES (:task, :org, :actor, :outcome, CAST(:envelope AS jsonb))
                   ON CONFLICT (task_id, author_id) DO UPDATE
                   SET outcome = EXCLUDED.outcome, sealed_fields = EXCLUDED.sealed_fields""",
            task=task["id"], org=task["insurer_id"], actor=actor["id"], outcome=latest["outcome"],
            envelope=json.dumps(envelope))


@router.post("/{task_id}/continue", dependencies=WRITE)
def resume(task_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "investigator")
    task = locked_task(db, task_id)
    if task["assignee_id"] != actor["id"]:
        raise absent("任务")
    if task["status"] != "rework":
        raise HTTPException(409, "只有待重新调查的任务可以继续调查。")
    execute(db, "UPDATE work.tasks SET status = 'in_progress' WHERE id = :id", id=task_id)
    history(db, actor, request, task_id, "resume", "rework", "in_progress")
    prefill_draft(db, request, actor, task)
    return {"status": "in_progress"}


@router.post("/{task_id}/submit", status_code=201, dependencies=WRITE)
def submit(task_id: UUID, payload: SubmitForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "investigator")
    task = locked_task(db, task_id)
    if task["status"] != "in_progress" or task["assignee_id"] != actor["id"]:
        raise HTTPException(409, "任务当前状态不允许提交。")
    ids = list(dict.fromkeys(payload.attachment_ids))
    if not ids and payload.outcome != "unavailable":
        raise HTTPException(422, "全部或部分取得须附至少一个已就绪的文件。")
    if ids:
        ready_files(db, task_id, actor["id"], ids)
    version_id = uuid4()
    sealed = fields(request).seal(task["insurer_id"], version_id, "report", {"description": payload.description})
    ordinal = execute(db, "SELECT reports.next_version(:task)", task=task_id).scalar_one()
    if ordinal is None:
        raise absent("任务")
    execute(
        db, """INSERT INTO reports.versions (id, task_id, insurer_id, author_id, version_no, outcome, sealed_fields)
               VALUES (:id, :task, :org, :actor, :ordinal, :outcome, CAST(:sealed AS jsonb))""",
        id=version_id, task=task_id, org=task["insurer_id"], actor=actor["id"], ordinal=ordinal,
        outcome=payload.outcome, sealed=json.dumps(sealed),
    )
    for attachment_id in ids:
        execute(db, """INSERT INTO reports.version_files (version_id, attachment_id, task_id, insurer_id)
                       VALUES (:version, :attachment, :task, :org)""",
                version=version_id, attachment=attachment_id, task=task_id, org=task["insurer_id"])
    execute(db, "DELETE FROM reports.drafts WHERE task_id = :task AND author_id = :actor",
            task=task_id, actor=actor["id"])
    execute(db, "UPDATE work.tasks SET status = 'pending_review' WHERE id = :id", id=task_id)
    history(db, actor, request, task_id, "submit", "in_progress", "pending_review")
    return {"id": version_id, "version_no": ordinal, "status": "pending_review"}


def add_fee(db, task):
    snapshot = one(
        db, """SELECT t.insurance_cents, t.service_cents,
                      coalesce(billing.reward_override(t.id, a.ordinal), a.reward_cents) AS reward_cents
               FROM work.tasks t JOIN work.task_assignments a ON a.task_id = t.id AND a.investigator_id = t.assignee_id
               WHERE t.id = :id ORDER BY a.ordinal DESC LIMIT 1""", id=task["id"],
    )
    if snapshot is None or any(value is None for value in snapshot.values()):
        raise HTTPException(409, "费用快照缺失，当前任务暂不能完成审核。")
    execute(
        db, """INSERT INTO billing.normal_fees (task_id, insurer_id, investigator_org_id, investigator_id,
                    task_type, insurance_cents, service_cents, reward_cents)
               VALUES (:task, :org, :company, :worker, :kind, :insurance_cents, :service_cents, :reward_cents)""",
        task=task["id"], org=task["insurer_id"], company=task["investigator_org_id"],
        worker=task["assignee_id"], kind=task["task_type"], **snapshot,
    )


@router.post("/{task_id}/review", dependencies=WRITE)
def review(task_id: UUID, payload: ReviewForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    task = locked_task(db, task_id)
    if task["status"] != "pending_review":
        raise HTTPException(409, "任务当前状态不允许审核。")
    version = one(
        db, """SELECT id, outcome FROM reports.versions WHERE task_id = :task ORDER BY version_no DESC LIMIT 1""",
        task=task_id,
    )
    if version is None or version["id"] != payload.version_id:
        raise HTTPException(409, "报告版本已更新，请刷新后再审核。")
    if payload.decision != "approve" and not payload.reason:
        raise HTTPException(422, "请填写审核原因。")
    if payload.decision == "approve":
        good_file = one(
            db, """SELECT a.id FROM reports.version_files f JOIN reports.attachments a ON a.id = f.attachment_id
                   WHERE f.version_id = :version AND a.status = 'ready' LIMIT 1""", version=payload.version_id,
        )
        if version["outcome"] == "unavailable" or not good_file:
            raise HTTPException(409, "报告缺少有效资料，无法认可。")
    reason = None
    if payload.reason:
        reason = json.dumps(fields(request).seal(task["insurer_id"], payload.version_id, "review",
                                                {"reason": payload.reason}))
    status = {"approve": "completed", "reject": "rework", "close_unavailable": "ended"}[payload.decision]
    execute(
        db, """INSERT INTO reports.reviews (version_id, task_id, insurer_id, reviewer_id, decision, reason)
               VALUES (:version, :task, :org, :actor, :decision, CAST(:reason AS jsonb))""",
        version=payload.version_id, task=task_id, org=task["insurer_id"], actor=actor["id"],
        decision=payload.decision, reason=reason,
    )
    execute(db, "UPDATE work.tasks SET status = :status WHERE id = :id", status=status, id=task_id)
    if status == "completed":
        add_fee(db, task)
    history(db, actor, request, task_id, payload.decision, "pending_review", status)
    return {"status": status}
