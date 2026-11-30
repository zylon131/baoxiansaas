"""Arm the first administrator and enroll authenticator seeds from controlled input."""

import argparse
import json
import os
import re
from uuid import uuid4

import pyotp
from cryptography.fernet import Fernet
from sqlalchemy import create_engine

from app.db import execute, one
from app.identity.auth import PASSWORDS
from app.security.fields import AUTH_SCOPE, configured_fields


def enroll(db, account: dict, ciphertext: bytes, action: str):
    execute(db, """UPDATE auth.credentials SET totp_seed_ciphertext = :seed, last_totp_step = NULL
                   WHERE user_id = :id""", seed=ciphertext, id=account["id"])
    execute(db, "DELETE FROM auth.sessions WHERE user_id = :id", id=account["id"])
    execute(
        db, """INSERT INTO identity.audit_events
               (actor_id, organization_id, resource_id, action, result, request_id)
               SELECT u.id, :org, :id, :action, 'success', :request
               FROM identity.users u JOIN identity.user_roles r ON r.user_id = u.id
               WHERE r.role = 'platform_admin'""",
        org=account["organization_id"], id=account["id"], action=action, request=uuid4(),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["first-admin", "enroll-mfa"])
    parser.add_argument("login")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", args.login):
        parser.error("Invalid account identifier.")

    seed = os.environ["AUTH_ENROLLMENT_SEED"]
    if not re.fullmatch(r"[A-Z2-7]{32}", seed):
        parser.error("Authenticator seed must be 32 base32 characters.")
    pyotp.TOTP(seed).now()
    crypto, cloud_auth = configured_fields()
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)
    with engine.begin() as db:
        execute(db, "SELECT pg_advisory_xact_lock(12479001)")
        if args.action == "first-admin":
            if one(db, "SELECT user_id FROM identity.user_roles WHERE role = 'platform_admin' LIMIT 1"):
                parser.error("The initial administrator has already been set up.")
            password = os.environ["AUTH_BOOTSTRAP_PASSWORD"]
            if not 12 <= len(password) <= 128:
                parser.error("Use a password of 12 to 128 characters.")
            org = one(db, """INSERT INTO identity.organizations (kind, name) VALUES ('platform', '平台运营')
                          RETURNING id""")
            account = one(
                db, """INSERT INTO identity.users (organization_id, organization_kind, login)
                       VALUES (:org, 'platform', :login) RETURNING id, organization_id""",
                org=org["id"], login=args.login,
            )
            execute(db, """INSERT INTO identity.user_roles (user_id, organization_id, organization_kind, role)
                           VALUES (:id, :org, 'platform', 'platform_admin')""",
                    id=account["id"], org=org["id"])
            execute(db, "INSERT INTO auth.credentials (user_id, password_hash) VALUES (:id, :hash)",
                    id=account["id"], hash=PASSWORDS.hash(password))
            action = "user.bootstrap"
        else:
            account = one(db, """SELECT id, organization_id FROM identity.users WHERE login = :login AND active
                              AND auth.role_codes(id) && ARRAY['platform_admin', 'supervisor', 'security_auditor']""",
                          login=args.login)
            if account is None:
                parser.error("No eligible active privileged account.")
            action = "user.mfa.enroll"
        if cloud_auth:
            ciphertext = json.dumps(crypto.seal(AUTH_SCOPE, account["id"], "totp", {"seed": seed})).encode("ascii")
        else:
            cipher = Fernet(os.environ["AUTH_ENCRYPTION_KEY"].encode("ascii"))
            ciphertext = cipher.encrypt(seed.encode("ascii"))
        enroll(db, account, ciphertext, action)

    print("Account operation complete.")


if __name__ == "__main__":
    main()
