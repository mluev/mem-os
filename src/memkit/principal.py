"""Who is asking, and what they may reach.

Every request resolves to exactly one `Principal`, and every query that touches
memory takes its scope set from that object rather than from configuration. The
service this replaces read the owner from settings in some forty handlers, which
meant a request could not name anyone: fine for one person, unusable for a team.

A caller reaches their personal workspace and every organization they belong
to. A request may select one of those workspaces, which narrows what it can
reach and becomes the place unaddressed writes go.

The rule for a scope inside a workspace the caller shares, but may not open, is
**403, not silence**. Filtering it away looks safer and is worse: the caller
cannot tell an empty result from a forbidden one, and neither can a test. A
workspace the caller is not in is different. Its contents do not exist for
them, so naming one is a 404 like any other unknown name.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import psycopg

from . import entities


class ScopeForbidden(Exception):
    """A scope outside the principal's set was named explicitly."""

    def __init__(self, scope: str) -> None:
        super().__init__(f"scope is not accessible: {scope}")
        self.scope = scope


class UnknownScope(Exception):
    """No entity has that slug or id."""

    def __init__(self, scope: str) -> None:
        super().__init__(f"unknown scope: {scope}")
        self.scope = scope


class AmbiguousScope(Exception):
    """A name that means something different in several of the caller's workspaces.

    Picking one would send a write to an organization nobody chose.
    """

    def __init__(self, scope: str, options: list[str]) -> None:
        super().__init__(
            f"{scope!r} exists in several workspaces; use one of: {', '.join(sorted(options))}"
        )
        self.scope = scope


class SubjectOutsideWorkspace(ValueError):
    """A memory may not be about something its readers have no part in."""

    def __init__(self) -> None:
        super().__init__("a memory cannot be about something outside the workspace it is saved in")


@dataclass(frozen=True)
class Workspace:
    id: str
    slug: str
    name: str
    kind: str
    role: str

    @property
    def is_organization(self) -> bool:
        return self.kind == "team"


@dataclass(frozen=True)
class Principal:
    user_id: str
    handle: str
    display_name: str
    role: str
    auth_kind: str
    own_entity_id: str
    team_entity_id: str | None
    allowed_scope_ids: frozenset[str] = field(default_factory=frozenset)
    writable_scope_ids: frozenset[str] = field(default_factory=frozenset)
    # Every workspace the caller belongs to, whether or not one is selected.
    workspaces: tuple[Workspace, ...] = ()
    # The one this request selected, or None for all of them.
    workspace_id: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def default_scope_id(self) -> str:
        """Where a write goes when it names no scope: private unless told otherwise."""
        return self.workspace_id or self.own_entity_id

    @property
    def active_workspace_ids(self) -> list[str]:
        """The workspaces this request looks in."""
        return [self.workspace_id] if self.workspace_id else [w.id for w in self.workspaces]

    def workspace(self, workspace_id: str) -> Workspace | None:
        return next((w for w in self.workspaces if w.id == workspace_id), None)

    def owns_workspace(self, workspace_id: str) -> bool:
        found = self.workspace(workspace_id)
        return found is not None and found.role == "owner"

    def may_read(self, scope_id: str) -> bool:
        return scope_id in self.allowed_scope_ids

    def may_write(self, scope_id: str) -> bool:
        return scope_id in self.writable_scope_ids

    def require_read(self, scope_id: str) -> str:
        if not self.may_read(scope_id):
            raise ScopeForbidden(scope_id)
        return scope_id

    def require_write(self, scope_id: str) -> str:
        if not self.may_write(scope_id):
            raise ScopeForbidden(scope_id)
        return scope_id

    def scopes(self) -> list[str]:
        """The read set as a sorted list, for SQL and Qdrant filters."""
        return sorted(self.allowed_scope_ids)


def load(
    conn: psycopg.Connection,
    user_id: str,
    *,
    auth_kind: str = "api_key",
    workspace: str | None = None,
) -> Principal:
    """Build the principal for a user from their entities and memberships.

    `workspace` selects one by slug or id, or `personal`. One the user does not
    belong to is unknown, not forbidden.
    """
    user = conn.execute(
        "SELECT * FROM users WHERE id=%s AND disabled_at IS NULL", (user_id,)
    ).fetchone()
    if user is None:
        raise LookupError(f"unknown or disabled user: {user_id}")
    own = entities.ensure_user_entity(conn, user_id=user_id, display_name=str(user["display_name"]))
    workspaces = (
        Workspace(str(own["id"]), str(own["slug"]), str(own["name"]), "user", "owner"),
        *(
            Workspace(str(o["id"]), str(o["slug"]), str(o["name"]), "team", str(o["member_role"]))
            for o in entities.organizations(conn, user_id)
        ),
    )
    selected: str | None = None
    if workspace:
        chosen = (
            workspaces[0]
            if workspace == "personal"
            else next((w for w in workspaces if workspace in (w.id, w.slug)), None)
        )
        if chosen is None:
            raise UnknownScope(workspace)
        selected = chosen.id
    reachable = [
        row
        for row in entities.visible_to(conn, user_id)
        if selected is None or str(row["workspace_id"]) == selected
    ]
    # "The team" is only a meaningful phrase when there is one it could be.
    candidates = [w.id for w in workspaces if w.is_organization and selected in (None, w.id)]
    return Principal(
        user_id=str(user["id"]),
        handle=str(user["handle"]),
        display_name=str(user["display_name"]),
        role=str(user["role"]),
        auth_kind=auth_kind,
        own_entity_id=str(own["id"]),
        team_entity_id=candidates[0] if len(candidates) == 1 else None,
        allowed_scope_ids=frozenset(str(row["id"]) for row in reachable),
        writable_scope_ids=frozenset(str(row["id"]) for row in reachable if row["writable"]),
        workspaces=workspaces,
        workspace_id=selected,
    )


def _looks_like_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def scope_for_workspace(
    conn: psycopg.Connection, principal: Principal, workspace: str | None
) -> str:
    """The scope a conversation in this repository belongs to.

    A repository name is not a scope, but people register it as an alias of the
    project it builds, so resolving it is what makes an agent's live capture
    and a later bulk import of the same transcripts agree.

    Only the selected workspace is searched, or the personal one when none is
    selected. Names are chosen by whoever is in an organization, so searching
    all of them would let a colleague's alias publish a private repository.

    A name that leads nowhere the speaker can write falls back to that
    workspace rather than refusing. The alternative is losing the turn over a
    naming coincidence.
    """
    fallback = principal.default_scope_id
    if not principal.may_write(fallback):
        raise ScopeForbidden(fallback)
    if not workspace:
        return fallback
    match = entities.resolve_alias(
        conn, workspace, user_id=principal.user_id, workspace_id=fallback
    )
    if match is None or str(match["workspace_id"]) != fallback:
        return fallback
    scope_id = str(match["id"])
    return scope_id if principal.may_write(scope_id) else fallback


def find_entities(conn: psycopg.Connection, principal: Principal, reference: str) -> list[Any]:
    """Every entity the caller could mean by this reference.

    A reference is an id, a slug, or `workspace/slug`. Only the workspaces this
    request looks in are searched, plus the people in them. An entity anywhere
    else is absent, not forbidden: saying otherwise would confirm it exists.
    """
    active = principal.active_workspace_ids
    if _looks_like_uuid(reference):
        rows = conn.execute("SELECT * FROM entities WHERE id=%s", (reference,)).fetchall()
    elif "/" in reference:
        root_slug, _, slug = reference.partition("/")
        root = next(
            (w for w in principal.workspaces if w.slug == root_slug and w.id in active), None
        )
        row = entities.by_slug(conn, slug, workspace_id=root.id) if root else None
        rows = [row] if row else []
    else:
        rows = conn.execute(
            """SELECT * FROM entities WHERE slug=%s
                AND (workspace_id = ANY(%s::uuid[]) OR kind='user')""",
            (reference, active),
        ).fetchall()
    return [
        row
        for row in rows
        if str(row["workspace_id"]) in active
        or (row["kind"] == "user" and _is_colleague(conn, principal, str(row["user_id"])))
    ]


def _is_colleague(conn: psycopg.Connection, principal: Principal, user_id: str) -> bool:
    """Whether this person is in an organization the request looks in."""
    organizations = [
        w.id
        for w in principal.workspaces
        if w.is_organization and w.id in principal.active_workspace_ids
    ]
    return (
        conn.execute(
            "SELECT 1 FROM memberships WHERE user_id=%s AND entity_id = ANY(%s::uuid[]) LIMIT 1",
            (user_id, organizations),
        ).fetchone()
        is not None
    )


def _qualified(principal: Principal, row: Any) -> str:
    root = principal.workspace(str(row["workspace_id"]))
    return f"{root.slug}/{row['slug']}" if root and root.id != str(row["id"]) else str(row["slug"])


def find_entity(conn: psycopg.Connection, principal: Principal, reference: str) -> Any:
    """The one entity meant, or a refusal that says why.

    Readable entities are preferred, so a restricted project elsewhere does not
    make a name the caller uses every day ambiguous.
    """
    found = find_entities(conn, principal, reference)
    readable = [row for row in found if principal.may_read(str(row["id"]))]
    candidates = readable or found
    if not candidates:
        raise UnknownScope(reference)
    if len(candidates) > 1:
        raise AmbiguousScope(reference, [_qualified(principal, row) for row in candidates])
    return candidates[0]


def resolve_scope(
    conn: psycopg.Connection,
    principal: Principal,
    scope: str | None,
    *,
    write: bool = False,
) -> str:
    """Turn a caller-supplied scope into an id it is allowed to use.

    Accepts a slug, `workspace/slug`, an entity id, or the words `private` and
    `team`, because a hook config and a dashboard select should not have to
    agree on a format. A missing scope means the selected workspace, or the
    principal's own private space when none is -- the safe default, since a
    fact that should have been shared can be moved, while one that should not
    have been cannot be unshared.
    """
    if not scope:
        scope_id = principal.default_scope_id
    elif scope in ("private", "personal"):
        scope_id = principal.own_entity_id
    elif scope == "team":
        if principal.team_entity_id is None:
            organizations = [w.slug for w in principal.workspaces if w.is_organization]
            if len(organizations) > 1 and principal.workspace_id is None:
                raise AmbiguousScope("team", organizations)
            raise UnknownScope("team")
        scope_id = principal.team_entity_id
    else:
        scope_id = str(find_entity(conn, principal, scope)["id"])
    return principal.require_write(scope_id) if write else principal.require_read(scope_id)


def resolve_subject(
    conn: psycopg.Connection, principal: Principal, subject: str | None
) -> str | None:
    """Turn a caller-supplied subject into an entity id.

    A subject is attribution, not permission, so any entity the principal can
    see may be named -- including a colleague, whose private scope stays closed.
    """
    if not subject:
        return None
    row = find_entity(conn, principal, subject)
    subject_id = str(row["id"])
    if row["kind"] == "user" or principal.may_read(subject_id):
        return subject_id
    raise ScopeForbidden(subject)


def require_subject_fits(
    conn: psycopg.Connection, *, scope_id: str, subject_id: str | None
) -> None:
    """Refuse a memory about something outside the workspace it would live in."""
    if subject_id is not None and not entities.subject_allowed(
        conn, scope_id=scope_id, subject_id=subject_id
    ):
        raise SubjectOutsideWorkspace


def describe(principal: Principal, scopes: list[dict[str, Any]]) -> dict[str, Any]:
    """The `/v1/auth/me` payload."""
    return {
        "id": principal.user_id,
        "handle": principal.handle,
        "display_name": principal.display_name,
        "role": principal.role,
        "auth_kind": principal.auth_kind,
        "own_entity_id": principal.own_entity_id,
        "team_entity_id": principal.team_entity_id,
        "workspace_id": principal.workspace_id,
        "workspaces": [
            {
                "id": w.id,
                "slug": w.slug,
                "name": w.name,
                "kind": "organization" if w.is_organization else "personal",
                "role": w.role,
            }
            for w in principal.workspaces
        ],
        "scopes": scopes,
    }
