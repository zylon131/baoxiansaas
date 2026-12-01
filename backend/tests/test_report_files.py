from hashlib import sha256
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from PIL import Image

from app.db import execute, many, one, set_actor
from app.reports import file_parser
from app.reports.file_jobs import process_one
from app.reports.file_storage import FileStorage, FileUnavailable
from test_w1 import clients, csrf, installation
from test_w2 import TestKeyProvider, send
from test_w3 import report_crypto, seeded_task


class MemoryObjects(dict):
    """Isolated ciphertext object fixture used only by test code."""

    def put(self, key, value):
        self[key] = value

    def get(self, key, limit):
        if key not in self or len(self[key]) > limit:
            raise FileUnavailable()
        return self[key]

    def delete(self, key):
        self.pop(key, None)


def sample(kind="PNG"):
    buffer = BytesIO()
    first = Image.new("RGB", (420, 560), "white")
    if kind == "PDF":
        first.save(buffer, kind, save_all=True, append_images=[Image.new("RGB", (420, 560), "lightblue")])
    else:
        first.save(buffer, kind)
    return buffer.getvalue()


def upload(client, app, route, attachment, contents):
    return client.put(f"{route}/files/{attachment}", content=contents, headers={
        **csrf(client, app.state.origin), "Content-Type": "application/octet-stream",
    })


@pytest.fixture
def file_service(installation, monkeypatch):
    app = installation[0]
    objects = MemoryObjects()
    service = FileStorage(TestKeyProvider(), objects, file_parser.render)
    # PDF/JPEG/PNG decoding, preview generation and encryption run normally.
    # The OS scanner verdict and cloud providers are exercised separately.
    monkeypatch.setattr(file_parser, "scan", lambda data: None)
    app.state.file_storage = service
    try:
        yield service, objects
    finally:
        app.state.file_storage = None


def test_file_delivery_scope_and_original_hash(installation, clients, report_crypto, file_service):
    app, owner, runtime, actors, _, _ = installation
    service, objects = file_service
    source = sample("PDF")
    task, _ = seeded_task(installation)
    attachment = uuid4()
    route = f"/api/reports/tasks/{task}"
    worker = clients["field-a"]
    insurer = clients["insurer-a"]
    admin = clients["admin"]
    draft = {"outcome": "partial", "description": "虚构报告说明"}
    assert send(worker, app, "PUT", route + "/draft", draft).status_code == 204
    assert worker.get(route + "/draft").json()["description"] == draft["description"]
    assert clients["field-b"].get(route + "/draft").status_code == 404
    assert upload(clients["field-b"], app, route, attachment, source).status_code == 404
    response = upload(worker, app, route, attachment, source)
    assert response.status_code == 202, response.text
    assert response.json() == {"id": str(attachment), "status": "pending"}
    assert upload(worker, app, route, uuid4(), source).json()["id"] == str(attachment)
    report_body = {**draft, "attachment_ids": [str(attachment)]}
    assert send(worker, app, "POST", route + "/submit", report_body).status_code == 409
    with owner.begin() as db:
        row = one(db, "SELECT * FROM reports.attachments WHERE id = :id", id=attachment)
        sealed = one(db, "SELECT sealed_fields FROM reports.drafts WHERE task_id = :id", id=task)
        assert draft["description"] not in str(sealed)
        assert row["content_sha256"] == sha256(source).hexdigest()
    original_key = row["object_id"] + "/original"
    preview_key = row["object_id"] + "/preview"
    assert len(objects[original_key]) == len(source) + 28 and not objects[original_key].startswith(b"%PDF-")
    assert process_one(app.state.engine, service)
    assert worker.get(route + "/files").json()[0]["status"] == "ready"
    assert not objects[preview_key].startswith(b"PK")
    response = send(worker, app, "POST", route + "/submit", report_body)
    assert response.status_code == 201, response.text
    version_id = response.json()["id"]
    prefix = f"{route}/versions/{version_id}/files/{attachment}"
    assert admin.get(prefix + "/pages/1").status_code == 404
    assert clients["insurer-b"].get(prefix + "/pages/1").status_code == 404
    supervisor = clients["lead-a"]
    assert supervisor.get(prefix + "/pages/1").status_code == 404
    assert supervisor.get(route).status_code == 403
    preview_grant = f"{route}/preview-grants/{actors['lead-a']['id']}"
    cross_org_grant = f"{route}/preview-grants/{actors['field-b']['id']}"
    assert send(supervisor, app, "PUT", preview_grant, {"active": True}).status_code == 403
    assert send(admin, app, "PUT", cross_org_grant, {"active": True}).status_code == 403
    assert send(admin, app, "PUT", preview_grant, {"active": True}).status_code == 200
    assert admin.get(route + "/preview-grants").json()[0]["granted"] is True
    assert supervisor.get(f"/api/work/tasks/{task}").json()["can_read_report"] is True
    assert supervisor.get(route + "/versions/" + version_id).json()["description"] == draft["description"]
    supervisor_preview = supervisor.get(prefix + "/pages/2")
    assert supervisor_preview.status_code == 200
    assert send(supervisor, app, "POST", prefix + "/download", {}).status_code == 404
    assert send(supervisor, app, "POST", route + "/review", {"version_id": version_id, "decision": "approve"}).status_code == 403
    assert send(admin, app, "PUT", preview_grant, {"active": False}).status_code == 200
    assert supervisor.get(prefix + "/pages/2").status_code == 404
    assert supervisor.get(route + "/versions/" + version_id).status_code == 403
    preview = insurer.get(prefix + "/pages/2")
    assert preview.status_code == 200 and preview.headers["Cache-Control"] == "no-store"
    assert preview.headers["Content-Type"] == "image/jpeg"
    assert preview.content != supervisor_preview.content
    assert insurer.get(prefix + "/pages/3").status_code == 404
    with ZipFile(BytesIO(service.read(row, service.key(row), "preview"))) as pages:
        assert preview.content != pages.read("2.jpg")
    assert send(insurer, app, "POST", prefix + "/download", {}).status_code == 404

    insurer_id = actors["insurer-a"]["id"]
    actor_grant = f"{route}/download-grants/{insurer_id}"
    other_grant = f"{route}/download-grants/{actors['insurer-b']['id']}"
    assert send(insurer, app, "PUT", actor_grant, {"active": True}).status_code == 403
    assert send(admin, app, "PUT", other_grant, {"active": True}).status_code == 403
    assert send(admin, app, "PUT", actor_grant, {"active": True}).status_code == 200
    assert admin.get(route + "/download-grants").json()[0]["granted"] is True
    assert insurer.post(prefix + "/download").status_code == 403
    download = send(insurer, app, "POST", prefix + "/download", {})
    assert download.status_code == 200 and download.content == source
    assert download.headers["Content-Disposition"].startswith("attachment;")
    ciphertext = objects[original_key]
    objects[original_key] = ciphertext[:-1] + bytes([ciphertext[-1] ^ 1])
    assert send(insurer, app, "POST", prefix + "/download", {}).status_code == 503
    objects[original_key] = ciphertext
    assert send(admin, app, "PUT", actor_grant, {"active": False}).status_code == 200
    assert send(insurer, app, "POST", prefix + "/download", {}).status_code == 404
    decision = {"decision": "approve", "version_id": version_id}
    assert send(insurer, app, "POST", route + "/review", decision).status_code == 200
    with owner.begin() as db:
        assert one(db, "SELECT insurance_cents FROM billing.normal_fees WHERE task_id = :id", id=task) == {"insurance_cents": 12000}
        assert one(db, "SELECT task_id FROM reports.drafts WHERE task_id = :id", id=task) is None
        events = many(db, "SELECT action, result FROM identity.audit_events WHERE resource_id = :id", id=attachment)
        assert ("file.download", "success") in {tuple(event.values()) for event in events}
        assert ("file.download", "denied") in {tuple(event.values()) for event in events}
        assert ("file.preview", "success") in {tuple(event.values()) for event in events}
    with runtime.begin() as db:
        set_actor(db, actors["insurer-b"])
        assert one(db, "SELECT id FROM reports.attachments WHERE id = :id", id=attachment) is None
        assert many(db, "SELECT id FROM reports.claim_file()") == []


def test_invalid_pending_and_unconfigured_cleanup(installation, clients, report_crypto, file_service, monkeypatch):
    app, owner, _, _, _, _ = installation
    service, objects = file_service
    task, _ = seeded_task(installation)
    route = f"/api/reports/tasks/{task}"
    worker = clients["field-a"]
    app.state.file_storage = None
    try:
        assert upload(worker, app, route, uuid4(), sample()).status_code == 503
    finally:
        app.state.file_storage = service
    assert upload(worker, app, route, uuid4(), b"not an accepted file").status_code == 422
    file_id = uuid4()
    assert upload(worker, app, route, file_id, b"%PDF-synthetic invalid input").status_code == 202
    assert process_one(app.state.engine, service)
    assert worker.get(route + "/files").json()[0]["failure"] == "invalid"
    assert process_one(app.state.engine, service)
    assert not objects
    assert send(worker, app, "DELETE", f"{route}/files/{file_id}", {}).status_code == 204
    assert process_one(app.state.engine, service)
    assert worker.get(route + "/files").json() == []

    file_id = uuid4()
    with monkeypatch.context() as unavailable:
        def fail_write(*args):
            raise FileUnavailable()

        unavailable.setattr(service, "write", fail_write)
        assert upload(worker, app, route, file_id, sample("JPEG")).status_code == 503
    with owner.begin() as db:
        job = one(db, "SELECT phase FROM reports.file_jobs WHERE attachment_id = :id", id=file_id)
        assert job["phase"] == "staging"
        execute(db, "UPDATE reports.file_jobs SET due_at = now() WHERE attachment_id = :id", id=file_id)
    assert process_one(app.state.engine, service)
    assert worker.get(route + "/files").json()[0]["failure"] == "interrupted"
    assert process_one(app.state.engine, service)
