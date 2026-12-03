import hashlib
import re
import secrets
import time
from typing import Annotated, Literal

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import Engine

from app.db import execute, one, set_actor
from app.security.audit import client_ip

SESSION_COOKIE = "__Host-investigation-session"
CSRF_COOKIE = "__Host-investigation-csrf"
SESSION_SECONDS = 8 * 3600
PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
TOKENS = re.compile(r"[A-Za-z0-9_-]{43}")

router = APIRouter(prefix="/api/auth")


class LoginForm(BaseModel):
    login: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=128)
    otp: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    entry: Literal["pc", "h5"] = "pc"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def engine(request: Request) -> Engine:
    return request.app.state.engine


def csrf_guard(request: Request):
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get("X-CSRF-Token", "")
    if (
        request.headers.get("Origin") != request.app.state.origin
        or not TOKENS.fullmatch(cookie)
        or not TOKENS.fullmatch(header)
        or not secrets.compare_digest(cookie, header)
    ):
        raise HTTPException(403, "安全校验失败，请刷新页面后重试。")


def signed_token(request: Request) -> str | None:
    value = request.cookies.get(SESSION_COOKIE, "")
    return digest(value) if TOKENS.fullmatch(value) else None


def actor_transaction(request: Request):
    token = signed_token(request)
    if token is None:
        raise HTTPException(401, "请登录后继续。")
    with engine(request).begin() as db:
        actor = one(db, "SELECT * FROM auth.session_actor(:digest)", digest=token)
        if actor is None:
            raise HTTPException(401, "会话已失效，请重新登录。")
        set_actor(db, actor)
        yield db, actor


ActorTransaction = Annotated[tuple, Depends(actor_transaction, scope="function")]


@router.get("/csrf")
def csrf_token(request: Request, response: Response):
    token = request.cookies.get(CSRF_COOKIE, "")
    if not TOKENS.fullmatch(token):
        token = secrets.token_urlsafe(32)
        response.set_cookie(CSRF_COOKIE, token, secure=True, httponly=True, samesite="lax")
    return {"token": token}


def check_password(hash_value: str, password: str) -> bool:
    try:
        return PASSWORDS.verify(hash_value, password)
    except VerifyMismatchError:
        return False


def valid_totp_step(cipher: Fernet, ciphertext: bytes, code: str) -> int | None:
    try:
        seed = cipher.decrypt(ciphertext).decode("ascii")
    except InvalidToken:
        raise HTTPException(503, "身份验证暂不可用，请联系管理员。") from None
    return match_totp_step(seed, code)


def match_totp_step(seed: str, code: str) -> int | None:
    totp = pyotp.TOTP(seed)
    current = int(time.time()) // totp.interval
    for step in (current, current - 1, current + 1):
        if secrets.compare_digest(totp.at(step * totp.interval), code):
            return step
    return None


@router.post("/login", dependencies=[Depends(csrf_guard)])
def login(payload: LoginForm, request: Request, response: Response):
    login_name = payload.login.strip().lower()
    host = client_ip(request) or "unknown"
    with engine(request).begin() as db:
        ip_allowed = execute(
            db, "SELECT auth.record_attempt(:subject, 60)", subject=digest("ip:" + host),
        ).scalar_one()
        account_allowed = ip_allowed and execute(
            db, "SELECT auth.record_attempt(:subject, 8)", subject=digest("account:" + login_name),
        ).scalar_one()
    if not account_allowed:
        raise HTTPException(429, "登录尝试过多，请稍后重试。", headers={"Retry-After": "300"})

    with engine(request).begin() as db:
        account = one(db, "SELECT * FROM auth.login_info(:login)", login=login_name)
        password_hash = account["password_hash"] if account is not None else DUMMY_HASH
        if not check_password(password_hash, payload.password.get_secret_value()) or account is None:
            raise HTTPException(401, "账号或密码不正确。")

        if account["mfa_required"]:
            ciphertext = account["totp_seed_ciphertext"]
            if ciphertext is None:
                raise HTTPException(403, "此账号须先由管理员登记验证器。")
            if payload.otp is None:
                raise HTTPException(401, {"code": "mfa_required", "message": "请输入验证器中的六位验证码。"})
            if request.app.state.cloud_auth:
                seed = request.app.state.fields.totp_seed(account["user_id"], ciphertext)
                step = match_totp_step(seed, payload.otp)
            else:
                step = valid_totp_step(request.app.state.cipher, ciphertext, payload.otp)
            if step is None or not execute(
                db, "SELECT auth.consume_totp(:account, :step)", account=account["user_id"], step=step,
            ).scalar_one():
                raise HTTPException(401, "验证码无效或已使用，请输入下一组验证码。")

        token = secrets.token_urlsafe(32)
        old_token = signed_token(request)
        if old_token:
            execute(db, "SELECT auth.close_session(:digest)", digest=old_token)
        execute(
            db, "SELECT auth.open_session(:account, :digest, :verified)",
            account=account["user_id"], digest=digest(token), verified=account["mfa_required"],
        )
        # 登录成功即清零该账号的尝试计数：限流只针对连续失败。
        execute(db, "SELECT auth.clear_attempts(:subject)", subject=digest("account:" + login_name))
        actor = one(db, "SELECT * FROM auth.session_actor(:digest)", digest=digest(token))
        if actor is None:
            raise HTTPException(401, "账号不可用，请联系管理员。")
        if payload.entry == "h5" and "investigator" not in actor["roles"]:
            raise HTTPException(403, "此入口供调查员使用，请从工作台登录。")

    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS,
                        secure=True, httponly=True, samesite="lax")
    return actor


@router.get("/me")
def me(transaction: ActorTransaction):
    return transaction[1]


@router.post("/logout", status_code=204, dependencies=[Depends(csrf_guard)])
def logout(request: Request):
    token = signed_token(request)
    if token:
        with engine(request).begin() as db:
            execute(db, "SELECT auth.close_session(:digest)", digest=token)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="lax")
    return response
