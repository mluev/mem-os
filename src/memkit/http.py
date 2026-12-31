"""Shared HTTP authentication, resource ownership and response helpers."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from typing import Annotated, Any

import psycopg
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response
from fastapi.security import APIKeyHeader

from . import (
    auth,
    maintenance,
    outbox,
)
from . import (
    principal as principal_module,
)
from .config import Settings, get_settings
from .db import iso
from .principal import Principal, UnknownScope

SESSION_COOKIE = "memkit_session"
WORKSPACE_HEADER = "X-Memkit-Workspace"
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
logger = logging.getLogger(__name__)


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    with request.app.state.db.borrow() as conn:
        yield conn


def client_address(request: Request) -> str:
    """Who is calling, for counting attempts. Set from a trusted proxy only."""
    return request.client.host if request.client else "unknown"


def open_browser_session(
    conn: psycopg.Connection,
    request: Request,
    response: Response,
    settings: Settings,
    *,
    user_id: str,
) -> None:
    """Sign a browser in with a cookie its pages cannot read."""
    token = auth.start_session(
        conn,
        user_id=user_id,
        ttl_days=settings.session_ttl_days,
        ip=client_address(request),
        user_agent=request.headers.get("user-agent"),
    )
    set_session_cookie(response, settings, token)


def set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    """Hand the browser its session, for as long as the session itself lasts."""
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_days * 86_400,
        path="/",
    )


def _memory_id(value: str) -> str:
    """Reject an id that cannot exist before Postgres is asked about it.

    `memories.id` is a uuid column, so a malformed string is a type error, and
    an unparseable id would surface as a 500 rather than the miss it is.
    """
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise HTTPException(404, "unknown memory") from exc


def get_principal(
    request: Request,
    x_api_key: Annotated[str | None, Depends(_api_key_header)] = None,
    memkit_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
    x_requested_with: Annotated[str | None, Header()] = None,
    x_memkit_workspace: Annotated[str | None, Header()] = None,
    conn: psycopg.Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """Resolve the caller, or refuse.

    A key wins over a cookie when both are present: an agent that sends a key
    means to act as that key's user, and silently preferring an ambient browser
    session would be the more surprising of the two.

    The workspace header narrows the request to one workspace. It selects among
    those the caller already belongs to and can never add one.
    """
    if x_api_key:
        user_id = auth.resolve_api_key(conn, x_api_key)
        if user_id is None:
            raise HTTPException(401, "invalid or revoked API key")
        return _load(conn, user_id, "api_key", x_memkit_workspace)
    if memkit_session:
        user_id = auth.resolve_session(conn, memkit_session, ttl_days=settings.session_ttl_days)
        if user_id is None:
            raise HTTPException(401, "session is expired or revoked")
        if request.method not in _SAFE_METHODS and x_requested_with != auth.CSRF_VALUE:
            # A cross-origin form post cannot set this header, and CORS is
            # closed, so its absence on a mutation means the request did not
            # come from the dashboard.
            raise HTTPException(403, f"cookie-authenticated writes require {auth.CSRF_HEADER}")
        return _load(conn, user_id, "session", x_memkit_workspace)
    raise HTTPException(401, "authentication required")


def _load(
    conn: psycopg.Connection, user_id: str, auth_kind: str, workspace: str | None
) -> Principal:
    try:
        return principal_module.load(conn, user_id, auth_kind=auth_kind, workspace=workspace)
    except UnknownScope as exc:
        raise HTTPException(404, "unknown workspace") from exc


def require_browser(principal: Principal = Depends(get_principal)) -> Principal:
    """A person at the dashboard, not a key.

    Letting something new in needs a password behind it. If a key could, one
    that leaked could make itself a successor and outlive being revoked.
    """
    if principal.auth_kind != "session":
        raise HTTPException(403, "sign in to the dashboard to do this")
    return principal


def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_admin:
        raise HTTPException(403, "administrator role required")
    return principal


# Whose conversations a caller may open, as a predicate over a session `s`. Their
# own, in any workspace this request looks in and they still belong to; and any
# conversation held in a scope they can read, unless it predates sharing.
SESSION_READABLE = """(
    (s.user_id = %(user)s AND s.scope_id IN (
        SELECT id FROM entities WHERE workspace_id = ANY(%(workspaces)s::uuid[])))
    OR (NOT s.author_only AND s.scope_id = ANY(%(scopes)s::uuid[]))
)"""


def session_access(principal: Principal) -> dict[str, Any]:
    """Parameters for `SESSION_READABLE`."""
    return {
        "user": principal.user_id,
        "workspaces": principal.active_workspace_ids,
        "scopes": principal.scopes(),
    }


def judge_configured(settings: Settings) -> bool:
    from . import judge

    if judge.provider_of(settings.judge_model) == "gemini":
        return bool(settings.gemini_api_key or settings.vertex_project)
    return bool(settings.anthropic_api_key)


def _outbox_state(
    conn: psycopg.Connection, collection: str, entity_id: str | int
) -> tuple[bool, str | None]:
    row = conn.execute(
        """SELECT id,status FROM index_outbox
            WHERE collection=%s AND entity_id=%s
            ORDER BY id DESC LIMIT 1""",
        (collection, str(entity_id)),
    ).fetchone()
    if row is None:
        return True, None
    return row["status"] == "done", str(row["id"])


def _drain(
    request: Request,
) -> None:
    if not getattr(request.app.state, "index_ready", False):
        return
    try:
        with request.app.state.db.borrow() as conn:
            outbox.drain(conn, request.app.state.qdrant, request.app.state.embedder, limit=100)
    except maintenance.MaintenanceBusy:
        return  # The worker retries after the stable generation is activated.
    except Exception:
        request.app.state.index_ready = False
        logger.warning("inline index drain failed; worker will retry")


def _wake_worker(
    request: Request,
) -> None:
    running = getattr(request.app.state, "worker", None)
    if running is not None:
        running.wake()


def _memory_summary(row: Any) -> dict[str, Any]:
    """The shape every list and panel reports a memory in.

    It carries the slugs as well as the names because a name is not a link: a
    predecessor revision or an entity panel has to be able to navigate to the
    scope or subject it mentions.
    """
    data = dict(row)
    return {
        "id": str(data["id"]),
        "text": data["text"],
        "kind": data["kind"],
        "importance": float(data["importance"]),
        "confidence": float(data["confidence"]),
        "review_status": data["review_status"],
        "source_role": data["source_role"],
        "status": data.get("status"),
        "scope": data.get("scope_name"),
        "scope_slug": data.get("scope_slug"),
        "subject": data.get("subject_name"),
        "subject_slug": data.get("subject_slug"),
        "tags": list(data.get("tags") or []),
        "created_at": iso(data.get("created_at")),
        "updated_at": iso(data["updated_at"]),
        "revision": int(data["revision"]),
        "document_date": iso(data.get("document_date")),
        "event_dates": list(data.get("event_dates") or []),
        "is_static": bool(data.get("is_static", False)),
        "source_count": int(data.get("source_count") or 1),
    }
