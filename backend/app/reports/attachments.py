import asyncio
import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
from threading import BoundedSemaphore
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.db import execute, many, one
from app.identity.auth import ActorTransaction, actor_transaction
from app.identity.manage import WRITE, absent, require
from app.reports.file_storage import FORMATS, MAX_FILE, FileUnavailable, InvalidFile, media_type, watermark
from app.reports.workflow import AttachmentOutcome, MAX_REPORT_BYTES
from app.security.audit import audit
from app.work.catalog import Trimmed, fields
from app.work.tasks import locked_task

router = APIRouter(prefix="/api/reports/tasks")
upload_slots = asyncio.Semaphore(2)
read_slots = BoundedSemaphore(2)
draft_files = """a.task_id = :task AND a.uploaded_by = :actor AND NOT a.discarded
                 AND a.envelope IS NOT NULL AND NOT EXISTS (
                     SELECT 1 FROM reports.version_files v WHERE v.attachment_id = a.id
                 )"""
current_actor = contextmanager(actor_transaction)
Grant = Literal["download", "preview"]


class DraftForm(Trimmed):
    outcome: AttachmentOutcome
    description: str = Field(default="", max_length=2000)


class GrantForm(Trimmed):
    active: bool


def storage(request):
    service = request.app.state.file_storage
    if service is None:
        raise HTTPException(503, "附件服务暂不可用，请联系管理员。")
    return service


def draft_task(db, actor, task_id, *, lock=False):
    require(actor, "investigator")
    task = locked_task(db, task_id) if lock else one(
        db, "SELECT id, insurer_id, assignee_id, status FROM work.tasks WHERE id = :task", task=task_id,
    )
    if task is None or task["assignee_id"] != actor["id"]:
        raise absent("任务")
    if task["status"] != "in_progress":
        raise HTTPException(409, "当前任务状态不允许编辑报告。")
    return task


def check_upload(request, task_id):
    with current_actor(request) as (db, actor):
        draft_task(db, actor, task_id)
    return storage(request)


@router.get("/{task_id}/draft")
def get_draft(task_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    task = draft_task(db, actor, task_id)
    draft = one(db, "SELECT outcome, sealed_fields FROM reports.drafts WHERE task_id = :task AND author_id = :actor",
                task=task_id, actor=actor["id"])
    data = {"outcome": "unavailable", "description": ""}
    if draft:
        data["outcome"] = draft["outcome"]
        data.update(fields(request).open(task["insurer_id"], task_id, "report-draft-" + str(actor["id"]),
                                         draft["sealed_fields"], ("description",)))
        audit(db, actor, request.state.request_id, "report.draft_read", task_id)
    return {**data, "files_enabled": request.app.state.file_storage is not None,
            "attachments": get_files(db, actor, task_id),
            "sample_url": getattr(request.app.state, "demo_sample_url", None)}


@router.put("/{task_id}/draft", dependencies=WRITE, status_code=204)
def save_draft(task_id: UUID, payload: DraftForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    task = draft_task(db, actor, task_id, lock=True)
    envelope = fields(request).seal(task["insurer_id"], task_id, "report-draft-" + str(actor["id"]),
                                    {"description": payload.description})
    execute(db, """INSERT INTO reports.drafts (task_id, insurer_id, author_id, outcome, sealed_fields)
                   VALUES (:task, :org, :actor, :outcome, CAST(:envelope AS jsonb))
                   ON CONFLICT (task_id, author_id) DO UPDATE
                   SET outcome = EXCLUDED.outcome, sealed_fields = EXCLUDED.sealed_fields""",
            task=task_id, org=task["insurer_id"], actor=actor["id"], outcome=payload.outcome,
            envelope=json.dumps(envelope))
    audit(db, actor, request.state.request_id, "report.draft_save", task_id)


def get_files(db, actor, task_id):
    return many(db, f"""SELECT a.id, a.media_type, a.byte_size, a.status, a.failure
                        FROM reports.attachments a WHERE {draft_files} ORDER BY a.created_at, a.id""",
                task=task_id, actor=actor["id"])


@router.get("/{task_id}/files")
def list_files(task_id: UUID, transaction: ActorTransaction):
    db, actor = transaction
    draft_task(db, actor, task_id)
    return get_files(db, actor, task_id)


def reserve(task_id, file_id, data, request, service):
    try:
        mime = media_type(data)
    except InvalidFile:
        raise HTTPException(422, "请选择有效的 JPG、PNG 或 PDF 文件。") from None
    digest = hashlib.sha256(data).hexdigest()
    with current_actor(request) as (db, actor):
        task = draft_task(db, actor, task_id, lock=True)
        row = one(db, f"SELECT a.* FROM reports.attachments a WHERE a.id = :id AND {draft_files}",
                  id=file_id, task=task_id, actor=actor["id"])
        if row is not None:
            if row["content_sha256"] != digest or row["status"] == "failed":
                raise HTTPException(409, "此上传记录不可重用，请重新选择文件。")
            return row, None
        existing = one(db, f"""SELECT a.* FROM reports.attachments a WHERE {draft_files}
                                AND a.content_sha256 = :digest AND a.status <> 'failed'
                                ORDER BY a.created_at LIMIT 1""", task=task_id, actor=actor["id"], digest=digest)
        if existing:
            return existing, None
        total = one(db, f"""SELECT coalesce(sum(a.byte_size), 0) AS size, count(*) AS count
                            FROM reports.attachments a WHERE {draft_files} AND a.status <> 'failed'""",
                    task=task_id, actor=actor["id"])
        if total["size"] + len(data) > MAX_REPORT_BYTES or total["count"] >= 80:
            raise HTTPException(422, "草稿最多保存 80 个有效附件，合计不能超过 200 MB。")
        row = {"id": file_id, "insurer_id": task["insurer_id"], "object_id": f"reports/{task['insurer_id']}/{file_id}",
               "status": "pending", "media_type": mime, "byte_size": len(data), "content_sha256": digest}
        envelope, key = service.generate(row)
        execute(db, """INSERT INTO reports.attachments (id, task_id, insurer_id, uploaded_by, status,
                             media_type, byte_size, object_id, content_sha256, envelope)
                       VALUES (:id, :task, :insurer_id, :actor, :status, :media_type, :byte_size, :object_id,
                               :content_sha256, CAST(:envelope AS jsonb))""",
                task=task_id, actor=actor["id"], envelope=json.dumps(envelope), **row)
        if not execute(db, "SELECT reports.stage_file(:id)", id=file_id).scalar_one():
            raise FileUnavailable()
        audit(db, actor, request.state.request_id, "file.stage", file_id)
    return row, key


def upload(task_id, file_id, data, request, service):
    row, key = reserve(task_id, file_id, data, request, service)
    file_id = row["id"]
    with current_actor(request) as (db, actor):
        draft_task(db, actor, task_id, lock=True)
        if execute(db, "SELECT reports.queue_file(:id)", id=file_id).scalar_one():
            service.write(row, key if key is not None else service.key(row), "original", data)
            audit(db, actor, request.state.request_id, "file.upload", file_id)
        row = one(db, "SELECT id, status FROM reports.attachments WHERE id = :id AND NOT discarded", id=file_id)
        if row is None or row["status"] == "failed":
            raise HTTPException(409, "上传已结束，请重新选择文件。")
        return row


@router.put("/{task_id}/files/{file_id}", dependencies=WRITE, status_code=202)
async def upload_file(task_id: UUID, file_id: UUID, request: Request):
    service = await run_in_threadpool(check_upload, request, task_id)
    if upload_slots.locked():
        raise HTTPException(429, "当前上传较多，请稍后重试。")
    async with upload_slots:
        data = BytesIO()
        try:
            async with asyncio.timeout(100):
                async for chunk in request.stream():
                    if len(chunk) + data.tell() > MAX_FILE:
                        raise HTTPException(413, "单个文件不能超过 30 MB。")
                    data.write(chunk)
        except (ClientDisconnect, TimeoutError):
            raise HTTPException(408, "上传连接中断，请重试。") from None
        return await run_in_threadpool(upload, task_id, file_id, data.getvalue(), request, service)


@router.delete("/{task_id}/files/{file_id}", dependencies=WRITE, status_code=204)
def discard(task_id: UUID, file_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    draft_task(db, actor, task_id, lock=True)
    if not one(db, "SELECT id FROM reports.attachments WHERE id = :id AND task_id = :task", id=file_id, task=task_id):
        raise absent("附件")
    if not execute(db, "SELECT reports.discard_file(:id)", id=file_id).scalar_one():
        raise absent("附件")
    audit(db, actor, request.state.request_id, "file.discard", file_id)


@router.put("/{task_id}/{grant}-grants/{user_id}", dependencies=WRITE)
def change_grant(task_id: UUID, grant: Grant, user_id: UUID, payload: GrantForm, request: Request,
                 transaction: ActorTransaction):
    db, actor = transaction
    allowed = execute(db, f"SELECT reports.change_{grant}(:task, :user, :active)",
                      task=task_id, user=user_id, active=payload.active).scalar_one()
    audit(db, actor, request.state.request_id, f"file.change_{grant}_grant", task_id,
          result="success" if allowed else "denied", details={"user_id": str(user_id), "active": payload.active})
    if not allowed:
        return JSONResponse({"detail": "无法更改该账号的报告授权。"}, status_code=403)
    return {"active": payload.active}


@router.get("/{task_id}/{grant}-grants")
def report_grants(task_id: UUID, grant: Grant, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    return many(db, f"SELECT * FROM reports.{grant}_candidates(:task)", task=task_id)


def deliver(task_id, version_id, file_id, part, page, request, transaction):
    db, actor = transaction
    action = "file.download" if part == "original" else "file.preview"
    row = one(db, """SELECT a.* FROM reports.version_files f JOIN reports.attachments a ON a.id = f.attachment_id
                     WHERE f.task_id = :task AND f.version_id = :version AND a.id = :id AND a.status = 'ready'
                       AND NOT a.discarded AND a.envelope IS NOT NULL""", task=task_id, version=version_id, id=file_id)
    allowed = row and (
        execute(db, "SELECT reports.can_download(:task)", task=task_id).scalar_one() if part == "original"
        else 1 <= page <= row["page_count"] and ("insurer_staff" in actor["roles"] or execute(
            db, "SELECT reports.can_read_supervisor(:task)", task=task_id,
        ).scalar_one())
    )
    context = {"task_id": str(task_id), "version_id": str(version_id)}
    if not allowed:
        audit(db, actor, request.state.request_id, action, file_id, result="denied", details=context)
        return JSONResponse({"detail": "附件不存在或当前账号无权访问。"}, status_code=404)
    service = storage(request)
    if not read_slots.acquire(blocking=False):
        raise HTTPException(429, "当前附件请求较多，请稍后重试。")
    try:
        data = service.read(row, service.key(row), part)
        if part == "preview":
            # 水印时间与界面口径一致，使用北京时间。
            viewed_at = f"{datetime.now(timezone(timedelta(hours=8))):%Y-%m-%d %H:%M} 北京时间"
            data = watermark(data, page, actor["login"], viewed_at)
            context["page"] = page
    finally:
        read_slots.release()
    audit(db, actor, request.state.request_id, action, file_id, details=context)
    if part == "original":
        extension = FORMATS[row["media_type"]]
        return Response(data, media_type="application/octet-stream", headers={
            "Content-Disposition": f'attachment; filename="report-{file_id}.{extension}"',
        })
    return Response(data, media_type="image/jpeg")


@router.get("/{task_id}/versions/{version_id}/files/{file_id}/pages/{page}")
def preview_file(task_id: UUID, version_id: UUID, file_id: UUID, page: int, request: Request,
                 transaction: ActorTransaction):
    return deliver(task_id, version_id, file_id, "preview", page, request, transaction)


@router.post("/{task_id}/versions/{version_id}/files/{file_id}/download", dependencies=WRITE)
def download_file(task_id: UUID, version_id: UUID, file_id: UUID, request: Request, transaction: ActorTransaction):
    return deliver(task_id, version_id, file_id, "original", 0, request, transaction)
