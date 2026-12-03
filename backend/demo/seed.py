import os
from uuid import uuid4

from cryptography.fernet import Fernet
from sqlalchemy import create_engine

from app.db import execute, one
from app.identity.auth import PASSWORDS
from demo.entrypoint import require_demo_database

ORGS = {
    "platform": ("platform", "虚构服务平台"),
    "insurer": ("insurer", "虚构甲保险公司"),
    "team": ("investigator", "虚构乙调查公司"),
}
ACCOUNTS = {
    "admin": ("platform", "platform_admin"),
    "finance": ("platform", "finance"),
    "auditor": ("platform", "security_auditor"),
    "insurer": ("insurer", "insurer_staff"),
    "supervisor": ("team", "supervisor"),
    "investigator": ("team", "investigator"),
}
TYPES = ("initial", "follow_up", "discharge")
# 没有验证器就登录不了的演示账号：种子必须由部署环境提供。
MFA_REQUIRED = {"auditor"}


def create_account(db, cipher, organization, kind, account, role, password, totp_seed=None):
    """建一个演示账号并返回用户编号：登录名为 demo-<账号名>，口令散列入库，验证器种子（如有）加密保存。"""
    context = {"org": organization, "kind": kind, "login": "demo-" + account}
    user = one(db, """INSERT INTO identity.users (organization_id, organization_kind, login)
                      VALUES (:org, :kind, :login) RETURNING id""", **context)["id"]
    execute(db, """INSERT INTO identity.user_roles (organization_id, organization_kind, user_id, role)
                   VALUES (:org, :kind, :user, :role)""", user=user, role=role, **context)
    execute(db, """INSERT INTO auth.credentials (user_id, password_hash, totp_seed_ciphertext)
                   VALUES (:user, :digest, :totp)""",
            user=user, digest=PASSWORDS.hash(password),
            totp=cipher.encrypt(totp_seed.encode("ascii")) if totp_seed else None)
    return user


def seed():
    require_demo_database("MIGRATION_DATABASE_URL")
    cipher = Fernet(os.environ["AUTH_ENCRYPTION_KEY"].encode("ascii"))
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)
    with engine.begin() as db:
        execute(db, "SELECT pg_advisory_xact_lock(12479001)")
        if one(db, "SELECT id FROM identity.users WHERE login = 'demo-admin'"):
            print("Demo accounts already initialized.")
            return
        directory = {}
        for key, (kind, name) in ORGS.items():
            directory[key] = one(db, "INSERT INTO identity.organizations (kind, name) VALUES (:kind, :name) RETURNING id",
                                 kind=kind, name=name)["id"]
        accounts = {}
        for account, (org, role) in ACCOUNTS.items():
            totp_name = "DEMO_" + account.upper() + "_TOTP"
            accounts[account] = create_account(
                db, cipher, directory[org], ORGS[org][0], account, role,
                os.environ["DEMO_" + account.upper() + "_PASSWORD"],
                os.environ[totp_name] if account in MFA_REQUIRED else os.getenv(totp_name))
        insurer, team = directory["insurer"], directory["team"]
        execute(db, "INSERT INTO identity.partnerships (insurer_id, investigator_id) VALUES (:insurer, :team)",
                insurer=insurer, team=team)
        hospital = one(db, "INSERT INTO work.hospitals (name) VALUES ('虚构春山医院') RETURNING id")["id"]
        execute(db, """INSERT INTO work.hospital_coverage (organization_id, investigator_id, hospital_id)
                       VALUES (:team, :user, :hospital)""", team=team, user=accounts["investigator"], hospital=hospital)
        for kind in TYPES:
            execute(db, """INSERT INTO work.organization_prices (organization_id, organization_kind, task_type, cents)
                           VALUES (:insurer, 'insurer', :kind, 12000), (:team, 'investigator', :kind, 7000)""",
                    insurer=insurer, team=team, kind=kind)
            execute(db, """INSERT INTO work.investigator_rates (organization_id, investigator_id, task_type, cents)
                           VALUES (:team, :user, :kind, 2100)""", team=team, user=accounts["investigator"], kind=kind)
        execute(db, """INSERT INTO identity.audit_events (actor_id, organization_id, resource_id, action, result, request_id)
                       VALUES (:admin, :platform, :platform, 'demo.bootstrap', 'success', :request)""",
                admin=accounts["admin"], platform=directory["platform"], request=uuid4())
    print("Demo organizations, accounts and prices initialized.")


if __name__ == "__main__":
    seed()
