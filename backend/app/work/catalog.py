import json
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db import execute, many, one
from app.identity.auth import ActorTransaction
from app.identity.manage import WRITE, absent, require
from app.security.audit import audit
from app.security.fields import CryptographyUnavailable, FieldCrypto

router = APIRouter(prefix="/api/work")
INJURED_FIELDS = ("name", "phone", "notes")


class Trimmed(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class HospitalForm(Trimmed):
    name: str = Field(min_length=1, max_length=120)
    active: bool = True


class CaseForm(Trimmed):
    case_number: str = Field(min_length=1, max_length=80)
    accident_date: date | None = None


class InjuryForm(Trimmed):
    hospital_id: UUID
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)


class CoverageForm(BaseModel):
    hospital_ids: list[UUID] = Field(max_length=50)

    @field_validator("hospital_ids")
    @classmethod
    def unique_hospitals(cls, values):
        return list(dict.fromkeys(values))


def fields(request: Request) -> FieldCrypto:
    crypto = request.app.state.fields
    if crypto is None:
        raise CryptographyUnavailable()
    return crypto


def active_hospital(db, hospital_id: UUID, *, lock: bool = False):
    if lock:
        available = execute(db, "SELECT work.lock_active_hospital(:id)", id=hospital_id).scalar_one()
    else:
        available = one(db, "SELECT id FROM work.hospitals WHERE id = :id AND active", id=hospital_id)
    if not available:
        raise HTTPException(409, "医院已停用或不存在，请重新选择。")


def investigator(db, org: UUID, user: UUID, *, editing_coverage=False):
    lock = "FOR NO KEY UPDATE OF u" if editing_coverage else "FOR SHARE OF u"
    member = one(
        db, f"""SELECT u.id, u.login FROM identity.users u
               WHERE u.id = :id AND u.organization_id = :org AND u.active AND EXISTS (
                 SELECT 1 FROM identity.user_roles r WHERE r.user_id = u.id AND r.role = 'investigator'
               ) {lock}""", id=user, org=org,
    )
    if member is None:
        raise HTTPException(409, "调查员已停用或不属于当前调查公司。")
    return member


@router.get("/hospitals")
def hospitals(transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin", "insurer_staff", "supervisor", "investigator")
    return many(db, "SELECT id, name, active FROM work.hospitals ORDER BY name, id")


@router.post("/hospitals", status_code=201, dependencies=WRITE)
def add_hospital(payload: HospitalForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    item = one(
        db, """INSERT INTO work.hospitals (name, active) VALUES (:name, :active)
               RETURNING id, name, active""", **payload.model_dump(),
    )
    audit(db, actor, request.state.request_id, "hospital.create", item["id"])
    return item


@router.put("/hospitals/{hospital_id}", dependencies=WRITE)
def update_hospital(hospital_id: UUID, payload: HospitalForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "platform_admin")
    item = one(db, """UPDATE work.hospitals SET name = :name, active = :active WHERE id = :id
                      RETURNING id, name, active""", id=hospital_id, **payload.model_dump())
    if item is None:
        raise absent("医院")
    audit(db, actor, request.state.request_id, "hospital.update", hospital_id, details={"active": payload.active})
    return item


@router.get("/partners")
def active_partners(transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    return many(db, "SELECT * FROM work.active_partners()")


@router.get("/investigators")
def investigators(transaction: ActorTransaction, hospital_id: UUID | None = None):
    db, actor = transaction
    require(actor, "supervisor")
    # 已配置标准报酬的任务类型：缺少报酬的调查员无法被派单，界面据此置灰并说明去向。
    return many(
        db, """SELECT u.id, u.login,
                   ARRAY_REMOVE(ARRAY[
                     CASE WHEN work.investigator_rate(u.id, 'initial') IS NOT NULL THEN 'initial' END,
                     CASE WHEN work.investigator_rate(u.id, 'follow_up') IS NOT NULL THEN 'follow_up' END,
                     CASE WHEN work.investigator_rate(u.id, 'discharge') IS NOT NULL THEN 'discharge' END
                   ], NULL) AS rated_types,
                   ARRAY(SELECT c.hospital_id FROM work.hospital_coverage c
                         WHERE c.investigator_id = u.id ORDER BY c.hospital_id) AS hospital_ids,
                   EXISTS (SELECT 1 FROM work.hospital_coverage c
                           WHERE c.investigator_id = u.id AND c.hospital_id = :hospital) AS covers_hospital
               FROM identity.users u
               WHERE u.organization_id = :org AND u.active
                 AND EXISTS (SELECT 1 FROM identity.user_roles r WHERE r.user_id = u.id AND r.role = 'investigator')
               ORDER BY covers_hospital DESC, u.login""",
        hospital=hospital_id, org=actor["organization_id"],
    )


@router.put("/investigators/{user_id}/coverage", dependencies=WRITE)
def set_coverage(user_id: UUID, payload: CoverageForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "supervisor")
    investigator(db, actor["organization_id"], user_id, editing_coverage=True)
    for hospital_id in sorted(payload.hospital_ids):
        active_hospital(db, hospital_id, lock=True)
    execute(db, "DELETE FROM work.hospital_coverage WHERE investigator_id = :id", id=user_id)
    for hospital_id in payload.hospital_ids:
        execute(db, """INSERT INTO work.hospital_coverage (organization_id, investigator_id, hospital_id)
                       VALUES (:org, :user, :hospital)""",
                org=actor["organization_id"], user=user_id, hospital=hospital_id)
    audit(db, actor, request.state.request_id, "investigator.coverage", user_id,
          details={"hospital_count": len(payload.hospital_ids)})
    return {"hospital_ids": payload.hospital_ids}


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def mask_person_name(name: str) -> str:
    text = name.strip()
    if len(text) <= 1:
        return text
    if len(text) == 2:
        return text[0] + "*"
    return text[0] + "*" * min(len(text) - 2, 3) + text[-1]


@router.get("/cases")
def cases(transaction: ActorTransaction, response: Response, number: str | None = None,
          offset: int = Query(0, ge=0)):
    db, actor = transaction
    require(actor, "insurer_staff")
    if number and number.strip():
        params = {"number": f"%{escape_like(number.strip())}%"}
        condition = r"WHERE c.case_number ILIKE :number ESCAPE '\'"
    else:
        params = {}
        condition = ""
    response.headers["X-Total-Count"] = str(
        execute(db, f"SELECT count(*) FROM work.cases c {condition}", **params).scalar_one()
    )
    return many(db, f"""SELECT c.id, c.case_number, c.owner_id, c.accident_date, c.created_at,
                               (SELECT count(*) FROM work.injured i WHERE i.case_id = c.id) AS injured_count,
                               (SELECT count(*) FROM work.tasks t WHERE t.case_id = c.id) AS task_count
                       FROM work.cases c {condition} ORDER BY c.created_at DESC, c.id
                       LIMIT 100 OFFSET :offset""", offset=offset, **params)


@router.post("/cases", status_code=201, dependencies=WRITE)
def add_case(payload: CaseForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    item = one(db, """INSERT INTO work.cases (insurer_id, owner_id, case_number, accident_date)
                      VALUES (:org, :owner, :case_number, :accident_date)
                      RETURNING id, case_number, owner_id, accident_date, created_at""",
               org=actor["organization_id"], owner=actor["id"], **payload.model_dump())
    audit(db, actor, request.state.request_id, "case.create", item["id"])
    return item


@router.get("/cases/{case_id}")
def case_detail(case_id: UUID, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    item = one(db, """SELECT id, case_number, owner_id, accident_date, created_at
                      FROM work.cases WHERE id = :id""", id=case_id)
    if item is None:
        raise absent("案件")
    return item


@router.put("/cases/{case_id}", dependencies=WRITE)
def update_case(case_id: UUID, payload: CaseForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    item = one(db, """UPDATE work.cases SET case_number = :case_number, accident_date = :accident_date WHERE id = :id
                      RETURNING id, case_number, owner_id, accident_date, created_at""",
               id=case_id, **payload.model_dump())
    if item is None:
        raise absent("案件")
    audit(db, actor, request.state.request_id, "case.update", case_id)
    return item


def owned_case(db, case_id: UUID):
    if not one(db, "SELECT id FROM work.cases WHERE id = :id", id=case_id):
        raise absent("案件")


@router.get("/cases/{case_id}/injured")
def injured(case_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    owned_case(db, case_id)
    rows = many(db, """SELECT id, insurer_id, hospital_id, created_at, sealed_fields FROM work.injured
                       WHERE case_id = :id ORDER BY created_at, id LIMIT 100""", id=case_id)
    crypto = request.app.state.fields
    opened = False
    result = []
    for row in rows:
        insurer_id = row.pop("insurer_id")
        sealed = row.pop("sealed_fields")
        masked = None
        if crypto is not None and isinstance(sealed, dict) and sealed.get("fields"):
            try:
                private = crypto.open(insurer_id, row["id"], "injury", sealed, ("name",))
                masked = mask_person_name(private["name"])
                opened = True
            except CryptographyUnavailable:
                masked = None
        result.append({**row, "masked_name": masked})
    if opened:
        audit(db, actor, request.state.request_id, "injury.list", case_id, details={"count": len(result)})
    return result


@router.get("/injured/{injured_id}")
def injury_detail(injured_id: UUID, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    item = one(db, """SELECT id, case_id, insurer_id, hospital_id, sealed_fields FROM work.injured
                      WHERE id = :id""", id=injured_id)
    if item is None:
        raise absent("伤员记录")
    private = fields(request).open(item.pop("insurer_id"), injured_id, "injury", item.pop("sealed_fields"), INJURED_FIELDS)
    audit(db, actor, request.state.request_id, "injury.read", injured_id)
    return {**item, **private}


def save_injury(db, actor, request, case_id, injured_id, payload, *, update=False):
    active_hospital(db, payload.hospital_id, lock=True)
    sealed = fields(request).seal(actor["organization_id"], injured_id, "injury",
                                  payload.model_dump(include=set(INJURED_FIELDS)))
    values = {"id": injured_id, "hospital": payload.hospital_id, "sealed": json.dumps(sealed)}
    if update:
        item = one(db, """UPDATE work.injured SET hospital_id = :hospital, sealed_fields = CAST(:sealed AS jsonb)
                          WHERE id = :id RETURNING id, case_id, hospital_id, created_at""", **values)
        if item is None:
            raise absent("伤员记录")
    else:
        item = one(db, """INSERT INTO work.injured (id, case_id, insurer_id, hospital_id, sealed_fields)
                          VALUES (:id, :case, :org, :hospital, CAST(:sealed AS jsonb))
                          RETURNING id, case_id, hospital_id, created_at""",
                   case=case_id, org=actor["organization_id"], **values)
    audit(db, actor, request.state.request_id, "injury.update" if update else "injury.create", injured_id)
    return item


@router.post("/cases/{case_id}/injured", status_code=201, dependencies=WRITE)
def add_injury(case_id: UUID, payload: InjuryForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    owned_case(db, case_id)
    return save_injury(db, actor, request, case_id, uuid4(), payload)


@router.put("/injured/{injured_id}", dependencies=WRITE)
def update_injury(injured_id: UUID, payload: InjuryForm, request: Request, transaction: ActorTransaction):
    db, actor = transaction
    require(actor, "insurer_staff")
    item = one(db, "SELECT case_id FROM work.injured WHERE id = :id FOR UPDATE", id=injured_id)
    if item is None:
        raise absent("伤员记录")
    return save_injury(db, actor, request, item["case_id"], injured_id, payload, update=True)
