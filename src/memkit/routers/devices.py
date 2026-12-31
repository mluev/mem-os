"""Letting an agent in from the browser, and seeing what is signed in.

The two endpoints without a credential are for a machine that has none yet. One
opens a login, the other waits for the answer. Everything that decides one is
for a person at the dashboard, never for a key.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request

from .. import auth, devices, users
from ..db import iso
from ..http import SESSION_COOKIE, client_address, get_conn, require_browser
from ..principal import Principal
from ..schemas import (
    BrowserSessionsOut,
    DeviceCodeIn,
    DeviceLoginIn,
    DeviceLoginOut,
    DeviceRequestOut,
    DeviceTokenIn,
    DeviceTokenOut,
    FeedbackOut,
    SignOutIn,
)

router = APIRouter()

_TOO_MANY = "too many attempts; wait a minute"


@router.post("/v1/auth/device", status_code=201)
def start_device_login(
    body: DeviceLoginIn,
    request: Request,
    conn: psycopg.Connection = Depends(get_conn),
) -> DeviceLoginOut:
    """Ask to be let in. Somebody signed in to the dashboard has to approve it."""
    limiter: auth.RateLimiter = request.app.state.login_limiter
    key = f"device:{client_address(request)}"
    if not limiter.check(key):
        raise HTTPException(429, _TOO_MANY)
    # Every one is counted, because each writes a row for a stranger.
    limiter.record(key)
    with conn.transaction():
        started = devices.start(conn, name=body.name, address=client_address(request))
    return {
        "device_secret": started.secret,
        "user_code": started.code,
        "approve_path": f"/ui/device#{started.code}",
        "expires_at": iso(started.row["expires_at"]),
        "poll_seconds": devices.POLL_SECONDS,
    }


@router.post("/v1/auth/device/token")
def collect_device_token(
    body: DeviceTokenIn,
    conn: psycopg.Connection = Depends(get_conn),
) -> DeviceTokenOut:
    """Exchange an approved login for its key. It is handed over once."""
    try:
        with conn.transaction():
            claimed = devices.claim(conn, body.device_secret)
    except devices.LoginUnusable as exc:
        raise HTTPException(404, str(exc)) from exc
    if claimed.key is None or claimed.user_id is None:
        return {"status": claimed.status, "token": None, "key_id": None, "handle": None}
    user = users.by_id(conn, claimed.user_id)
    return {
        "status": claimed.status,
        "token": claimed.key.token,
        "key_id": claimed.key.id,
        "handle": user["handle"] if user else None,
    }


def _guarded(request: Request, principal: Principal) -> tuple[auth.RateLimiter, str]:
    """Count wrong codes per person, so nobody can try them until one is waiting."""
    limiter: auth.RateLimiter = request.app.state.login_limiter
    key = f"device-code:{principal.user_id}"
    if not limiter.check(key):
        raise HTTPException(429, _TOO_MANY)
    return limiter, key


@router.post("/v1/auth/device/lookup")
def look_up_device_login(
    body: DeviceCodeIn,
    request: Request,
    principal: Principal = Depends(require_browser),
    conn: psycopg.Connection = Depends(get_conn),
) -> DeviceRequestOut:
    """Which machine is asking, so the person can tell whether it is theirs."""
    limiter, key = _guarded(request, principal)
    try:
        row = devices.find(conn, body.code)
    except devices.LoginUnusable as exc:
        limiter.record(key)
        raise HTTPException(404, str(exc)) from exc
    return {
        "name": row["name"],
        "user_code": devices.format_code(devices.normalize_code(body.code)),
        "address": str(row["address"]) if row["address"] else None,
        "created_at": iso(row["created_at"]),
        "expires_at": iso(row["expires_at"]),
    }


def _answer(
    conn: psycopg.Connection, request: Request, principal: Principal, code: str, *, approve: bool
) -> dict[str, Any]:
    limiter, key = _guarded(request, principal)
    try:
        with conn.transaction():
            devices.answer(conn, code=code, user_id=principal.user_id, approve=approve)
    except devices.LoginUnusable as exc:
        limiter.record(key)
        raise HTTPException(404, str(exc)) from exc
    return {"recorded": True}


@router.post("/v1/auth/device/approve")
def approve_device_login(
    body: DeviceCodeIn,
    request: Request,
    principal: Principal = Depends(require_browser),
    conn: psycopg.Connection = Depends(get_conn),
) -> FeedbackOut:
    """Let the machine in as the caller. It can then reach all they can."""
    return _answer(conn, request, principal, body.code, approve=True)


@router.post("/v1/auth/device/deny")
def deny_device_login(
    body: DeviceCodeIn,
    request: Request,
    principal: Principal = Depends(require_browser),
    conn: psycopg.Connection = Depends(get_conn),
) -> FeedbackOut:
    return _answer(conn, request, principal, body.code, approve=False)


@router.get("/v1/auth/sessions")
def list_browser_sessions(
    principal: Principal = Depends(require_browser),
    conn: psycopg.Connection = Depends(get_conn),
    memkit_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> BrowserSessionsOut:
    """The browsers the caller is signed in on."""
    rows = auth.browser_sessions(conn, user_id=principal.user_id, current=memkit_session)
    return {
        "items": [
            {
                "id": str(row["id"]),
                "created_at": iso(row["created_at"]),
                "last_seen_at": iso(row["last_seen_at"]),
                "address": row["address"],
                "user_agent": row["user_agent"],
                "current": bool(row["current"]),
            }
            for row in rows
        ]
    }


@router.delete("/v1/auth/sessions/{browser_id}")
def end_browser_session(
    browser_id: str,
    principal: Principal = Depends(require_browser),
    conn: psycopg.Connection = Depends(get_conn),
) -> FeedbackOut:
    try:
        session_id = str(uuid.UUID(browser_id))
    except ValueError as exc:
        raise HTTPException(404, "unknown session") from exc
    with conn.transaction():
        ended = auth.revoke_browser_session(conn, session_id=session_id, user_id=principal.user_id)
    if not ended:
        raise HTTPException(404, "unknown session")
    return {"recorded": True}


@router.post("/v1/auth/sign-out-others")
def sign_out_others(
    body: SignOutIn,
    principal: Principal = Depends(require_browser),
    conn: psycopg.Connection = Depends(get_conn),
    memkit_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> FeedbackOut:
    """End every other browser session and, if asked, every approved agent."""
    with conn.transaction():
        auth.revoke_all_sessions(conn, user_id=principal.user_id, keep=memkit_session)
        if body.devices:
            auth.revoke_device_keys(conn, user_id=principal.user_id)
    return {"recorded": True}
