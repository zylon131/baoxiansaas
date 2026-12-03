import argparse
import os

from cryptography.fernet import Fernet
from sqlalchemy import create_engine

from app.db import execute, many, one
from demo.entrypoint import require_demo_database
from demo.seed import ACCOUNTS, ORGS, TYPES, create_account


def configure(restore=False):
    require_demo_database("MIGRATION_DATABASE_URL")
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)
    with engine.begin() as db:
        execute(db, "SELECT pg_advisory_xact_lock(12479001)")
        users = {row["login"]: row for row in many(db, """
            SELECT u.id, u.login, u.active, u.organization_id, o.kind, o.name,
                   auth.role_codes(u.id) AS roles
            FROM identity.users u JOIN identity.organizations o ON o.id = u.organization_id
            FOR UPDATE OF u
        """)}
        enabled = {"demo-admin", "demo-insurer", "demo-supervisor", "demo-auditor"}
        demo_logins = {"demo-" + account for account in ACCOUNTS}
        if any(row["active"] for login, row in users.items() if login not in demo_logins):
            raise RuntimeError("Unexpected active accounts in the demo database")
        if "demo-auditor" not in users:
            # 早于审计账号的演示库：在这里补建。审计是特权角色，必须登记验证器，口令与种子取自部署环境变量。
            create_account(db, Fernet(os.environ["AUTH_ENCRYPTION_KEY"].encode("ascii")),
                           users["demo-admin"]["organization_id"], "platform", "auditor",
                           ACCOUNTS["auditor"][1], os.environ["DEMO_AUDITOR_PASSWORD"],
                           os.environ["DEMO_AUDITOR_TOTP"])
            users["demo-auditor"] = one(db, """
                SELECT u.id, u.login, u.active, u.organization_id, o.kind, o.name,
                       auth.role_codes(u.id) AS roles
                FROM identity.users u JOIN identity.organizations o ON o.id = u.organization_id
                WHERE u.login = 'demo-auditor'""")
        for account, (org, role) in ACCOUNTS.items():
            login = "demo-" + account
            user = users.get(login)
            if account == "supervisor":
                allowed = [{role}, {role, "investigator"}]
            elif account == "admin":
                allowed = [{role}, {role, "finance"}]
            else:
                allowed = [{role}]
            if not user or (user["kind"], user["name"]) != ORGS[org] or set(user["roles"]) not in allowed:
                raise RuntimeError(f"Unexpected demo fixture for {login}")
        admin_user = users["demo-admin"]
        supervisor = users["demo-supervisor"]
        source = users["demo-investigator"]
        bindings = dict(target=supervisor["id"], source=source["id"], org=supervisor["organization_id"])
        if restore:
            execute(db, "DELETE FROM identity.user_roles WHERE user_id = :target AND role = 'investigator'",
                    target=supervisor["id"])
            execute(db, "DELETE FROM identity.user_roles WHERE user_id = :target AND role = 'finance'",
                    target=admin_user["id"])
        else:
            execute(db, """INSERT INTO identity.user_roles (user_id, organization_id, organization_kind, role)
                         VALUES (:target, :org, 'platform', 'finance') ON CONFLICT DO NOTHING""",
                    target=admin_user["id"], org=admin_user["organization_id"])
            execute(db, """INSERT INTO identity.user_roles (user_id, organization_id, organization_kind, role)
                         VALUES (:target, :org, 'investigator', 'investigator') ON CONFLICT DO NOTHING""",
                    target=supervisor["id"], org=supervisor["organization_id"])
            execute(db, """INSERT INTO work.hospital_coverage (organization_id, investigator_id, hospital_id)
                         SELECT :org, :target, hospital_id FROM work.hospital_coverage
                         WHERE investigator_id = :source AND organization_id = :org ON CONFLICT DO NOTHING""", **bindings)
            execute(db, """INSERT INTO work.investigator_rates (investigator_id, organization_id, task_type, cents)
                         SELECT :target, :org, task_type, cents FROM work.investigator_rates
                         WHERE investigator_id = :source AND organization_id = :org ON CONFLICT DO NOTHING""", **bindings)
            rates = many(db, "SELECT task_type FROM work.investigator_rates WHERE investigator_id = :target",
                         target=supervisor["id"])
            if {row["task_type"] for row in rates} != set(TYPES):
                raise RuntimeError("Investigator demo prices are incomplete")
        for login in sorted(demo_logins):
            active = restore or login in enabled
            execute(db, "UPDATE identity.users SET active = :active WHERE id = :user AND active <> :active",
                    active=active, user=users[login]["id"])
    print("Demo accounts separated" if restore else
          "Demo accounts enabled: demo-admin (admin+finance), demo-insurer, demo-supervisor, demo-auditor (security audit)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore", action="store_true")
    configure(parser.parse_args().restore)
