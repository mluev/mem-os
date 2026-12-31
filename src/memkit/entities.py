"""Entities, workspaces, memberships, and the aliases that resolve to them.

An entity is anything a memory can belong to or be about: a person, an
organization, a product, a project, a company. Two kinds are workspaces, the
roots every other entity lives under:

* `user` -- exactly one per user, and that user's personal workspace. Nobody
  else can read it, whatever memberships exist. Deleting it would orphan their
  memory, so it is created with them.
* `team` -- an organization. Its members share what is in it.

Two people may use one instance and share nothing. So every lookup by name
takes the workspaces it may look in, and nothing here answers for the instance
as a whole.

Aliases exist because conversation does not use slugs. Someone says "Саша" or
"the shop", and routing a fact to the right scope depends on turning that into
an entity. The normalised form is case-folded, which Cyrillic needs.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

import psycopg

from .db import Row, normalise_alias, slugify

SYSTEM_KINDS = frozenset({"user", "team"})
CREATABLE_KINDS = frozenset({"project", "product", "company", "person", "custom"})
MEMBER_ROLES = frozenset({"owner", "member", "viewer"})
WRITER_ROLES = frozenset({"owner", "member"})
# Words a request may use in place of a scope; a workspace named one of them
# could never be selected by its slug.
RESERVED_SLUGS = frozenset({"private", "personal", "team"})


def _unique_slug(conn: psycopg.Connection, base: str, workspace_id: str | None) -> str:
    """A free slug near `base`, suffixed only when it collides.

    `workspace_id` is None for a new workspace, whose slug must be free among
    all workspaces because it names the workspace in a URL.
    """
    slug = slugify(base)
    for attempt in range(200):
        candidate = slug if attempt == 0 else f"{slug[:57]}-{attempt + 1}"
        if workspace_id is None and candidate in RESERVED_SLUGS:
            continue
        taken = conn.execute(
            """SELECT 1 FROM entities WHERE slug=%(slug)s
                AND CASE WHEN %(workspace)s::uuid IS NULL THEN workspace_id = id
                         ELSE workspace_id = %(workspace)s::uuid END""",
            {"slug": candidate, "workspace": workspace_id},
        ).fetchone()
        if taken is None:
            return candidate
    raise ValueError(f"cannot find a free slug for {base!r}")


def create(
    conn: psycopg.Connection,
    *,
    kind: str,
    name: str,
    workspace_id: str | None = None,
    slug: str | None = None,
    description: str = "",
    visibility: str = "team",
    user_id: str | None = None,
    created_by: str | None = None,
    aliases: list[str] | None = None,
) -> Row:
    """Create an entity. Only the system creates a `user`.

    A workspace is its own root, so it takes no `workspace_id`; anything else
    must say where it lives. There is no default, because the wrong guess
    publishes a private project or hides a shared one.
    """
    name = name.strip()
    if not name:
        raise ValueError("entity name is required")
    if kind not in CREATABLE_KINDS | SYSTEM_KINDS:
        raise ValueError(f"unknown entity kind: {kind!r}")
    if visibility not in {"members", "team"}:
        raise ValueError("visibility must be 'members' or 'team'")
    if (kind in SYSTEM_KINDS) != (workspace_id is None):
        raise ValueError(
            "a workspace cannot be placed inside another"
            if kind in SYSTEM_KINDS
            else "an entity needs the workspace it belongs to"
        )
    entity_id = str(uuid.uuid4())
    row = conn.execute(
        """INSERT INTO entities
               (id,workspace_id,kind,name,slug,description,visibility,user_id,created_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            entity_id,
            workspace_id or entity_id,
            kind,
            name,
            slug or _unique_slug(conn, name, workspace_id),
            description.strip(),
            visibility,
            user_id,
            created_by,
        ),
    ).fetchone()
    if row is None:  # pragma: no cover - RETURNING cannot be empty here
        raise RuntimeError("entity insert returned no row")
    add_aliases(conn, entity_id=entity_id, aliases=[name, *(aliases or [])])
    if created_by is not None:
        set_member(conn, entity_id=entity_id, user_id=created_by, role="owner")
    return row


def create_organization(
    conn: psycopg.Connection, *, name: str, owner_user_id: str, slug: str | None = None
) -> Row:
    """A new organization with one owner. Nobody joins one automatically."""
    if slug is not None and slug in RESERVED_SLUGS:
        raise ValueError(f"{slug!r} is a reserved word")
    return create(conn, kind="team", name=name, slug=slug, created_by=owner_user_id)


def add_aliases(
    conn: psycopg.Connection,
    *,
    entity_id: str,
    aliases: list[str],
    workspace_id: str | None = None,
) -> list[str]:
    """Register alternate names, ignoring any already claimed.

    An alias is unique within a workspace: if two entities there answered to
    "Саша" the extractor could not route a fact about either, so the first
    claim wins and the caller can see what was skipped.

    `workspace_id` is where the name is used, by default where the entity
    lives. An organization naming one of its members passes its own id, so the
    nickname stays with the people who use it.
    """
    added: list[str] = []
    for alias in aliases:
        norm = normalise_alias(alias)
        if not norm:
            continue
        result = conn.execute(
            """INSERT INTO entity_aliases (entity_id,workspace_id,alias_norm,alias)
               SELECT id,COALESCE(%s::uuid,workspace_id),%s,%s FROM entities WHERE id=%s
               ON CONFLICT (workspace_id,alias_norm) DO NOTHING""",
            (workspace_id, norm, alias.strip(), entity_id),
        )
        if result.rowcount:
            added.append(alias.strip())
    return added


def remove_alias(
    conn: psycopg.Connection, *, entity_id: str, alias: str, workspace_id: str | None = None
) -> bool:
    result = conn.execute(
        """DELETE FROM entity_aliases a USING entities e
            WHERE e.id = a.entity_id AND a.entity_id=%s AND a.alias_norm=%s
              AND a.workspace_id = COALESCE(%s::uuid, e.workspace_id)""",
        (entity_id, normalise_alias(alias), workspace_id),
    )
    return bool(result.rowcount)


def aliases_of(
    conn: psycopg.Connection, entity_id: str, *, workspace_ids: Iterable[str] | None = None
) -> list[str]:
    """Names this entity answers to: its own, plus those used in `workspace_ids`.

    A person has one identity and may have a different nickname in each
    organization. Leaving `workspace_ids` out returns only the entity's own
    names, so a nickname is shown nowhere but where it was given.
    """
    return [
        str(row["alias"])
        for row in conn.execute(
            """SELECT DISTINCT a.alias FROM entity_aliases a JOIN entities e ON e.id = a.entity_id
                WHERE a.entity_id=%s
                  AND (a.workspace_id = e.workspace_id OR a.workspace_id = ANY(%s::uuid[]))
                ORDER BY a.alias""",
            (entity_id, list(workspace_ids or [])),
        )
    ]


def _resolve_in_organization(
    conn: psycopg.Connection, norm: str, organization_id: str
) -> list[Row]:
    """Who or what an organization means by a name.

    A name given inside the organization wins. Failing that, a member's own
    name counts, and two members sharing it are both returned.
    """
    named = conn.execute(
        """SELECT e.* FROM entity_aliases a JOIN entities e ON e.id = a.entity_id
            WHERE a.workspace_id=%(org)s AND a.alias_norm=%(norm)s AND e.archived_at IS NULL
              AND (e.workspace_id = %(org)s OR EXISTS (
                  SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
                   WHERE m.entity_id=%(org)s AND m.user_id = e.user_id
                     AND u.disabled_at IS NULL))""",
        {"org": organization_id, "norm": norm},
    ).fetchall()
    if named:
        return list(named)
    return list(
        conn.execute(
            """SELECT e.* FROM entity_aliases a
                 JOIN entities e ON e.id = a.entity_id AND e.kind='user'
                 JOIN memberships m ON m.entity_id=%s AND m.user_id = e.user_id
                 JOIN users u ON u.id = m.user_id AND u.disabled_at IS NULL
                WHERE a.workspace_id = e.id AND a.alias_norm=%s AND e.archived_at IS NULL""",
            (organization_id, norm),
        ).fetchall()
    )


def resolve_alias(
    conn: psycopg.Connection, name: str, *, user_id: str, workspace_id: str
) -> Row | None:
    """The entity this user means by a name in this workspace, or None.

    Exact normalised match only. A fuzzy match here would route a fact about one
    person into another person's profile, which is worse than not routing it:
    an unresolved name becomes a needs-attention item a human can fix. A name
    that fits two people is unresolved for the same reason.

    In a personal workspace the user's own names come first, then those of the
    organizations they belong to, because people talk about colleagues in
    private. The answer is attribution; it never grants access to a scope.
    """
    norm = normalise_alias(name)
    if not norm:
        return None
    root = by_id(conn, workspace_id)
    if root is None:
        return None
    if root["kind"] == "team":
        found = _resolve_in_organization(conn, norm, workspace_id)
    else:
        found = list(
            conn.execute(
                """SELECT e.* FROM entity_aliases a JOIN entities e ON e.id = a.entity_id
                    WHERE a.workspace_id=%s AND a.alias_norm=%s AND e.archived_at IS NULL""",
                (workspace_id, norm),
            ).fetchall()
        )
        if not found:
            for organization in organizations(conn, user_id):
                found += _resolve_in_organization(conn, norm, str(organization["id"]))
    distinct = {str(row["id"]): row for row in found}
    return next(iter(distinct.values())) if len(distinct) == 1 else None


def by_slug(conn: psycopg.Connection, slug: str, *, workspace_id: str) -> Row | None:
    return conn.execute(
        "SELECT * FROM entities WHERE workspace_id=%s AND slug=%s", (workspace_id, slug)
    ).fetchone()


def workspace_by_slug(conn: psycopg.Connection, slug: str) -> Row | None:
    """A workspace by the slug its URL uses. The caller checks who may enter."""
    return conn.execute(
        "SELECT * FROM entities WHERE slug=%s AND workspace_id = id", (slug,)
    ).fetchone()


def by_id(conn: psycopg.Connection, entity_id: str) -> Row | None:
    return conn.execute("SELECT * FROM entities WHERE id=%s", (entity_id,)).fetchone()


def workspace_of(conn: psycopg.Connection, entity_id: str) -> Row | None:
    """The root an entity lives under."""
    return conn.execute(
        "SELECT r.* FROM entities e JOIN entities r ON r.id = e.workspace_id WHERE e.id=%s",
        (entity_id,),
    ).fetchone()


def organizations(conn: psycopg.Connection, user_id: str) -> list[Row]:
    """The organizations a user belongs to, with their role in each."""
    return list(
        conn.execute(
            """SELECT e.*, m.role AS member_role FROM entities e
                 JOIN memberships m ON m.entity_id = e.id AND m.user_id = %s
                WHERE e.kind='team' AND e.archived_at IS NULL
                ORDER BY e.name, e.id""",
            (user_id,),
        )
    )


def shares_organization(conn: psycopg.Connection, user_id: str, other_user_id: str) -> bool:
    """Whether two users may know of each other at all."""
    if user_id == other_user_id:
        return True
    return (
        conn.execute(
            """SELECT 1 FROM memberships mine
                 JOIN entities org ON org.id = mine.entity_id AND org.kind='team'
                      AND org.archived_at IS NULL
                 JOIN memberships theirs ON theirs.entity_id = org.id AND theirs.user_id = %s
                WHERE mine.user_id = %s LIMIT 1""",
            (other_user_id, user_id),
        ).fetchone()
        is not None
    )


def subject_allowed(conn: psycopg.Connection, *, scope_id: str, subject_id: str) -> bool:
    """Whether a memory in this scope may be about this entity.

    The same database function guards the table, so asking first only turns the
    refusal into a readable one.
    """
    row = conn.execute(
        "SELECT memkit_subject_allowed(%s::uuid,%s::uuid) AS allowed", (scope_id, subject_id)
    ).fetchone()
    return bool(row and row["allowed"])


def own_entity(conn: psycopg.Connection, user_id: str) -> Row | None:
    return conn.execute("SELECT * FROM entities WHERE user_id=%s", (user_id,)).fetchone()


def set_member(
    conn: psycopg.Connection, *, entity_id: str, user_id: str, role: str = "member"
) -> None:
    if role not in MEMBER_ROLES:
        raise ValueError(f"unknown membership role: {role!r}")
    conn.execute(
        """INSERT INTO memberships (entity_id,user_id,role) VALUES (%s,%s,%s)
           ON CONFLICT (entity_id,user_id) DO UPDATE SET role=EXCLUDED.role""",
        (entity_id, user_id, role),
    )


def remove_member(conn: psycopg.Connection, *, entity_id: str, user_id: str) -> bool:
    result = conn.execute(
        "DELETE FROM memberships WHERE entity_id=%s AND user_id=%s", (entity_id, user_id)
    )
    return bool(result.rowcount)


def leave_organization(conn: psycopg.Connection, *, organization_id: str, user_id: str) -> bool:
    """End a membership and every listing inside the organization with it.

    Leaving the project listings would restore access to restricted projects
    if the person were ever let back in, which nobody would have decided.
    """
    removed = remove_member(conn, entity_id=organization_id, user_id=user_id)
    conn.execute(
        """DELETE FROM memberships m USING entities e
            WHERE e.id = m.entity_id AND e.workspace_id=%s AND m.user_id=%s""",
        (organization_id, user_id),
    )
    return removed


def members(conn: psycopg.Connection, entity_id: str) -> list[Row]:
    return list(
        conn.execute(
            """SELECT m.user_id, m.role, u.handle, u.display_name
                 FROM memberships m JOIN users u ON u.id = m.user_id
                WHERE m.entity_id=%s ORDER BY u.handle""",
            (entity_id,),
        )
    )


def ensure_user_entity(conn: psycopg.Connection, *, user_id: str, display_name: str) -> Row:
    """A user's personal workspace, created with the user.

    It joins them to nothing. Membership changes only when somebody creates an
    organization, accepts an invitation, or is removed; this runs on every
    request, and used to undo a removal at the next one.
    """
    existing = own_entity(conn, user_id)
    if existing is None:
        existing = create(
            conn,
            kind="user",
            name=display_name,
            user_id=user_id,
            created_by=user_id,
        )
    return existing


# What a user may read, and with `writes` what they may write. Personal
# workspaces answer to their owner alone, whatever memberships exist in them;
# an organization answers to its members, and a restricted entity inside one
# only to those listed on it. Losing the organization loses everything in it,
# including entities the user was listed on.
_REACHABLE = """
    SELECT e.*,
           (root.user_id = %(user)s OR (
               org.role = ANY(%(writers)s) AND (own.role IS NULL OR own.role = ANY(%(writers)s))
           )) AS writable
      FROM entities e
      JOIN entities root ON root.id = e.workspace_id
      LEFT JOIN memberships org ON org.entity_id = root.id AND org.user_id = %(user)s
      LEFT JOIN memberships own ON own.entity_id = e.id AND own.user_id = %(user)s
     WHERE e.archived_at IS NULL AND root.archived_at IS NULL
       AND (root.user_id = %(user)s
            OR (root.kind = 'team' AND org.user_id IS NOT NULL
                AND (e.id = root.id OR e.visibility = 'team' OR own.user_id IS NOT NULL)))
     ORDER BY e.kind, e.name, e.id
"""


def visible_to(conn: psycopg.Connection, user_id: str) -> list[Row]:
    """Every entity this user may read, each with whether they may write to it.

    Colleagues' personal workspaces are *not* included: the person is visible
    as a subject, their memory is not.
    """
    return list(conn.execute(_REACHABLE, {"user": user_id, "writers": sorted(WRITER_ROLES)}))


def writable_by(conn: psycopg.Connection, user_id: str) -> set[str]:
    """Scopes this user may write to."""
    return {str(row["id"]) for row in visible_to(conn, user_id) if row["writable"]}


def teammates(
    conn: psycopg.Connection, user_id: str, *, organization_id: str | None = None
) -> list[Row]:
    """User entities of everyone who shares an organization with this user.

    These are the people a fact can be *about*. Their personal workspaces stay
    closed; only their identity is shared. Naming one organization narrows the
    list to its members.
    """
    return list(
        conn.execute(
            """SELECT e.* FROM entities e JOIN users u ON u.id = e.user_id
                WHERE e.kind='user' AND e.user_id <> %(user)s AND u.disabled_at IS NULL
                  AND e.archived_at IS NULL
                  AND EXISTS (
                      SELECT 1 FROM memberships theirs
                        JOIN entities org ON org.id = theirs.entity_id AND org.kind='team'
                             AND org.archived_at IS NULL
                        JOIN memberships mine ON mine.entity_id = org.id
                             AND mine.user_id = %(user)s
                       WHERE theirs.user_id = e.user_id
                         AND (%(org)s::uuid IS NULL OR org.id = %(org)s::uuid))
                ORDER BY e.name, e.id""",
            {"user": user_id, "org": organization_id},
        )
    )


def for_prompt(
    conn: psycopg.Connection, *, user_id: str, workspace_id: str, limit: int = 40
) -> list[dict[str, Any]]:
    """The entity block the extractor sees, in a stable order.

    It covers the conversation's workspace and nothing else: an operation can
    name only what is listed, so a personal conversation cannot file into an
    organization, nor one organization's into another's.

    Order matters twice: the numbers are what operations refer to, and the cap
    means the tail is dropped, so the speaker, the organization, and its
    projects must come before other people. Every entry carries its aliases,
    since that is how a name in conversation becomes a scope.
    """
    own = own_entity(conn, user_id)
    ordered: list[Row] = []
    seen: set[str] = set()

    def push(row: Row | None) -> None:
        if row is None:
            return
        key = str(row["id"])
        if key not in seen:
            seen.add(key)
            ordered.append(row)

    push(own)
    inside = [row for row in visible_to(conn, user_id) if str(row["workspace_id"]) == workspace_id]
    for row in inside:
        if row["kind"] == "team":
            push(row)
    for row in inside:
        if row["kind"] not in SYSTEM_KINDS:
            push(row)
    if own is None or workspace_id != str(own["id"]):
        for row in teammates(conn, user_id, organization_id=workspace_id):
            push(row)

    described: list[dict[str, Any]] = []
    for row in ordered[:limit]:
        entity_id = str(row["id"])
        if own is not None and entity_id == str(own["id"]):
            label = "you, the speaker"
        elif row["kind"] == "user":
            label = "teammate"
        else:
            label = str(row["kind"])
        described.append(
            {
                "id": entity_id,
                "slug": row["slug"],
                "kind": row["kind"],
                "label": label,
                "name": row["name"],
                "aliases": [
                    alias
                    for alias in aliases_of(conn, entity_id, workspace_ids=[workspace_id])
                    if alias != row["name"]
                ],
            }
        )
    return described
