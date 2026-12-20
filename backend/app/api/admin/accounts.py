"""当前账号、密码、会话与多管理员账号。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ...core import sessions
from ...services import auth

router = APIRouter(tags=["admin-accounts"])


class PasswordBody(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class CreateUserBody(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=8, max_length=256)


class ResetPasswordBody(BaseModel):
    password: str = Field(min_length=8, max_length=256)


class DisabledBody(BaseModel):
    disabled: bool


def _guard(exc: auth.AuthError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/me")
def me(request: Request) -> dict:
    user = auth.current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录")
    return {"user": user, "sessions": auth.list_sessions(user["id"])}


@router.post("/password")
def change_password(body: PasswordBody, request: Request) -> dict:
    user = auth.current_user(request)
    assert user is not None
    try:
        auth.change_password(user, body.old_password, body.new_password)
    except auth.AuthError as exc:
        raise _guard(exc) from exc
    sessions.revoke_all(int(user["id"]), keep=sessions.current_token(request))
    return {"ok": True}


@router.delete("/sessions/{token_hash}")
def revoke_session(token_hash: str, request: Request) -> dict:
    current = auth.current_user(request)
    assert current is not None
    own = {row["token_hash"] for row in auth.list_sessions(int(current["id"]))}
    if token_hash not in own:
        raise HTTPException(status_code=404, detail="会话不存在")
    sessions.revoke_hash(token_hash)
    return {"ok": True}


@router.get("/accounts")
def list_accounts() -> dict:
    return {"items": auth.list_users()}


@router.post("/accounts")
def create_account(body: CreateUserBody) -> dict:
    try:
        return auth.create_user(body.username, body.password)
    except auth.AuthError as exc:
        raise _guard(exc) from exc


@router.post("/accounts/{user_id}/disabled")
def set_disabled(user_id: int, body: DisabledBody, request: Request) -> dict:
    current = auth.current_user(request)
    assert current is not None
    try:
        auth.set_disabled(user_id, body.disabled, int(current["id"]))
    except auth.AuthError as exc:
        raise _guard(exc) from exc
    return {"ok": True}


@router.post("/accounts/{user_id}/password")
def reset_password(user_id: int, body: ResetPasswordBody) -> dict:
    try:
        auth.reset_password(user_id, body.password)
    except auth.AuthError as exc:
        raise _guard(exc) from exc
    return {"ok": True}


@router.delete("/accounts/{user_id}")
def delete_account(user_id: int, request: Request) -> dict:
    current = auth.current_user(request)
    assert current is not None
    try:
        auth.delete_user(user_id, int(current["id"]))
    except auth.AuthError as exc:
        raise _guard(exc) from exc
    return {"ok": True}


@router.get("/login-history")
def login_history(limit: int = 30) -> dict:
    return {"items": auth.login_history(max(1, min(200, limit)))}
