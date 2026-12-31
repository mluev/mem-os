"""Organizations: creating one, who is in it, and inviting somebody.

An organization the caller is not in is unknown here, as it is everywhere. The
two invitation endpoints without a credential are for somebody who has no
account yet: what they hold is the link, and it says only which organization it
opens and who sent it.
"""

from __future__ import annotations

import uuid
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .. import auth, entities, organizations, users
from .. import principal as principal_module
from ..config import Settings, get_settings
from ..db import iso
from ..http import (
    client_address,
    get_conn,
    get_principal,
    open_browser_session,
)
from ..principal import Principal, UnknownScope, Workspace
from ..schemas import (
    FeedbackOut,
    InviteCreatedOut,
    InviteIn,
    InvitePreviewOut,
    InvitesOut,
    InviteTokenIn,
    OrganizationIn,
    OrganizationMemberIn,
    OrganizationMembersOut,
    RegisterIn,
    SessionOut,
    WorkspaceView,
)
from .identity import scope_summaries

router = APIRouter()


def _organization(principal: Principal, reference: str) -> Workspace:
    """An organization the caller is in, by slug or id."""
    for found in principal.workspaces:
        if (
            found.is_organization
            and reference in (found.id, found.slug)
            and found.id in principal.active_workspace_ids
        ):
            return found
    raise UnknownScope(reference)


def _owned(principal: Principal, reference: str) -> Workspace:
    found = _organization(principal, reference)
    if found.role != "owner":
        raise HTTPException(403, "only an owner of the organization may do this")
    return found


def _person(user_id: str) -> str:
    try:
        return str(uuid.UUID(user_id))
    except ValueError as exc:
        raise HTTPException(404, "not a member of this organization") from exc


def _view(conn: psycopg.Connection, user_id: str, organization_id: str) -> dict[str, Any]:
    row = next(
        row for row in entities.organizations(conn, user_id) if str(row["id"]) == organization_id
    )
    return {
        "id": organization_id,
        "slug": row["slug"],
        "name": row["name"],
        "kind": "organization",
        "role": row["member_role"],
    }


@router.post("/v1/organizations", status_code=201)
def create_organization(
    body: OrganizationIn,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> WorkspaceView:
    """Create an organization, owned by whoever creates it."""
    try:
        with conn.transaction():
            row = entities.create_organization(
                conn, name=body.name, slug=body.slug, owner_user_id=principal.user_id
            )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "that address is already taken") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _view(conn, principal.user_id, str(row["id"]))


@router.get("/v1/organizations/{organization}/members")
def list_organization_members(
    organization: str,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> OrganizationMembersOut:
    found = _organization(principal, organization)
    return {
        "items": [
            {
                "user_id": str(row["user_id"]),
                "handle": row["handle"],
                "display_name": row["display_name"],
                "role": row["role"],
                "joined_at": iso(row["joined_at"]),
                "disabled": row["disabled"],
            }
            for row in organizations.members(conn, found.id)
        ]
    }


@router.patch("/v1/organizations/{organization}/members/{user_id}")
def patch_organization_member(
    organization: str,
    user_id: str,
    body: OrganizationMemberIn,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> FeedbackOut:
    """Change what a member may do. Somebody not in yet has to be invited."""
    found = _owned(principal, organization)
    try:
        with conn.transaction():
            changed = organizations.set_role(
                conn, organization_id=found.id, user_id=_person(user_id), role=body.role
            )
    except organizations.LastOwner as exc:
        raise HTTPException(409, str(exc)) from exc
    if not changed:
        raise HTTPException(404, "not a member of this organization")
    return {"recorded": True}


@router.delete("/v1/organizations/{organization}/members/{user_id}")
def remove_organization_member(
    organization: str,
    user_id: str,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> FeedbackOut:
    """Remove a member, or leave. What they recorded there stays."""
    leaving = _person(user_id) == principal.user_id
    found = (_organization if leaving else _owned)(principal, organization)
    try:
        with conn.transaction():
            removed = organizations.remove(conn, organization_id=found.id, user_id=_person(user_id))
    except organizations.LastOwner as exc:
        raise HTTPException(409, str(exc)) from exc
    if not removed:
        raise HTTPException(404, "not a member of this organization")
    return {"recorded": True}


@router.get("/v1/organizations/{organization}/invites")
def list_invites(
    organization: str,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> InvitesOut:
    """Links that still work. The secret in each is not kept, so not shown."""
    found = _owned(principal, organization)
    return {"items": [_invite(row) for row in organizations.open_invites(conn, found.id)]}


def _invite(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "role": row["role"],
        "label": row["label"],
        "invited_by": row["invited_by"],
        "created_at": iso(row["created_at"]),
        "expires_at": iso(row["expires_at"]),
    }


@router.post("/v1/organizations/{organization}/invites", status_code=201)
def create_invite(
    organization: str,
    body: InviteIn,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> InviteCreatedOut:
    """Make a link that lets one person in. It is returned once."""
    found = _owned(principal, organization)
    with conn.transaction():
        minted = organizations.create_invite(
            conn,
            organization_id=found.id,
            created_by=principal.user_id,
            role=body.role,
            label=body.label,
        )
    return {
        **_invite({**minted.row, "invited_by": principal.display_name}),
        "token": minted.token,
    }


@router.delete("/v1/organizations/{organization}/invites/{invite_id}")
def revoke_invite(
    organization: str,
    invite_id: str,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> FeedbackOut:
    found = _owned(principal, organization)
    try:
        wanted = str(uuid.UUID(invite_id))
    except ValueError as exc:
        raise HTTPException(404, "unknown or already used invitation") from exc
    with conn.transaction():
        revoked = organizations.revoke_invite(conn, organization_id=found.id, invite_id=wanted)
    if not revoked:
        raise HTTPException(404, "unknown or already used invitation")
    return {"recorded": True}


def _find(conn: psycopg.Connection, request: Request, token: str) -> Any:
    """Look a link up, slowing down an address that keeps guessing."""
    limiter: auth.RateLimiter = request.app.state.login_limiter
    key = f"invite:{client_address(request)}"
    if not limiter.check(key):
        raise HTTPException(429, "too many attempts; wait a minute")
    try:
        return organizations.find_invite(conn, token)
    except organizations.InviteUnusable as exc:
        limiter.record(key)
        raise HTTPException(404, str(exc)) from exc


@router.post("/v1/invites/preview")
def preview_invite(
    body: InviteTokenIn,
    request: Request,
    conn: psycopg.Connection = Depends(get_conn),
) -> InvitePreviewOut:
    """What a link opens. A POST, so the secret stays out of logs and history."""
    row = _find(conn, request, body.token)
    return {
        "organization": row["organization"],
        "invited_by": row["invited_by"],
        "role": row["role"],
        "expires_at": iso(row["expires_at"]),
    }


@router.post("/v1/invites/accept")
def accept_invite(
    body: InviteTokenIn,
    request: Request,
    principal: Principal = Depends(get_principal),
    conn: psycopg.Connection = Depends(get_conn),
) -> WorkspaceView:
    """Join with the account already signed in."""
    _find(conn, request, body.token)
    try:
        with conn.transaction():
            joined = organizations.accept_invite(conn, token=body.token, user_id=principal.user_id)
    except organizations.AlreadyMember as exc:
        raise HTTPException(409, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _view(conn, principal.user_id, joined)


@router.post("/v1/invites/register", status_code=201)
def register_with_invite(
    body: RegisterIn,
    request: Request,
    response: Response,
    conn: psycopg.Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> SessionOut:
    """Create an account, join, and sign in, or do none of it.

    The link is checked before the password is hashed: hashing is slow on
    purpose, and must not be something a stranger can make the server do.
    """
    _find(conn, request, body.token)
    limiter: auth.RateLimiter = request.app.state.login_limiter
    try:
        with conn.transaction():
            user = users.create(
                conn,
                handle=body.handle,
                display_name=body.display_name,
                password=body.password,
            )
            user_id = str(user["id"])
            organizations.accept_invite(conn, token=body.token, user_id=user_id)
            open_browser_session(conn, request, response, settings, user_id=user_id)
    except psycopg.errors.UniqueViolation as exc:
        # Counted, so a link is not a way to list who has an account here.
        limiter.record(f"invite:{client_address(request)}")
        raise HTTPException(409, "that handle is already taken") from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    caller = principal_module.load(conn, user_id, auth_kind="session")
    return {"user": principal_module.describe(caller, scope_summaries(conn, caller))}
