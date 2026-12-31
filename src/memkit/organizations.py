"""Who is in an organization, and how somebody new gets in.

Membership changes in four ways: creating an organization, accepting an
invitation, being changed by an owner, and leaving. Everything here that adds,
demotes or removes somebody takes the organization's row lock first. Two owners
who leave at the same moment would otherwise each see the other and both go,
and the lock only helps while every path takes it.

An invitation is a link its sender passes on themselves, because there is no
mail server. Whoever holds it can use it, so it works once, for seven days, and
only while the person who made it still owns the organization: an owner who has
been removed must not be able to let themselves back in. Only the hash is
stored, as with keys and sessions.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from typing import NamedTuple

import psycopg

from . import auth, entities
from .db import Row, utcnow

INVITE_TTL = timedelta(days=7)

# An invitation somebody can still use. Read wherever invitations are shown or
# spent, so a list never offers one that would be refused.
_USABLE = """
    i.accepted_at IS NULL AND i.revoked_at IS NULL AND i.expires_at > now()
    AND EXISTS (SELECT 1 FROM entities o WHERE o.id = i.organization_id
                   AND o.kind = 'team' AND o.archived_at IS NULL)
    AND EXISTS (SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
                 WHERE m.entity_id = i.organization_id AND m.user_id = i.created_by
                   AND m.role = 'owner' AND u.disabled_at IS NULL)
"""


class LastOwner(ValueError):
    def __init__(self) -> None:
        super().__init__("the last owner cannot leave; make somebody else an owner first")


class InviteUnusable(LookupError):
    """Unknown, used, expired and withdrawn links are answered alike."""

    def __init__(self) -> None:
        super().__init__("this invitation is no longer valid; ask for a new one")


class AlreadyMember(ValueError):
    def __init__(self) -> None:
        super().__init__("you are already in this organization")


class MintedInvite(NamedTuple):
    row: Row
    token: str


def lock(conn: psycopg.Connection, organization_id: str) -> Row:
    """Serialise membership changes in one organization until the transaction ends."""
    row = conn.execute(
        "SELECT * FROM entities WHERE id=%s AND kind='team' FOR UPDATE", (organization_id,)
    ).fetchone()
    if row is None:
        # A lock that matched nothing holds nothing, so going on would be unsafe.
        raise LookupError("unknown organization")
    return row


def _role(conn: psycopg.Connection, organization_id: str, user_id: str) -> str | None:
    row = conn.execute(
        "SELECT role FROM memberships WHERE entity_id=%s AND user_id=%s",
        (organization_id, user_id),
    ).fetchone()
    return str(row["role"]) if row else None


def _require_another_owner(conn: psycopg.Connection, organization_id: str, user_id: str) -> None:
    """Refuse to take away the last owner who can still sign in."""
    others = conn.execute(
        """SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
            WHERE m.entity_id=%s AND m.user_id<>%s AND m.role='owner'
              AND u.disabled_at IS NULL LIMIT 1""",
        (organization_id, user_id),
    ).fetchone()
    if others is None:
        raise LastOwner


def set_role(
    conn: psycopg.Connection, *, organization_id: str, user_id: str, role: str, add: bool = False
) -> bool:
    """Change a member's role. False when they are not a member and `add` is off.

    `add` is for the operator's command line. Over HTTP nobody is put into an
    organization without accepting an invitation.
    """
    lock(conn, organization_id)
    current = _role(conn, organization_id, user_id)
    if current is None and not add:
        return False
    if current == "owner" and role != "owner":
        _require_another_owner(conn, organization_id, user_id)
    entities.set_member(conn, entity_id=organization_id, user_id=user_id, role=role)
    return True


def remove(conn: psycopg.Connection, *, organization_id: str, user_id: str) -> bool:
    """End a membership. False when there was none."""
    lock(conn, organization_id)
    current = _role(conn, organization_id, user_id)
    if current is None:
        return False
    if current == "owner":
        _require_another_owner(conn, organization_id, user_id)
    return entities.leave_organization(conn, organization_id=organization_id, user_id=user_id)


def members(conn: psycopg.Connection, organization_id: str) -> list[Row]:
    return list(
        conn.execute(
            """SELECT m.user_id, m.role, m.created_at AS joined_at,
                      u.handle, u.display_name, u.disabled_at IS NOT NULL AS disabled
                 FROM memberships m JOIN users u ON u.id = m.user_id
                WHERE m.entity_id=%s ORDER BY u.display_name, u.handle""",
            (organization_id,),
        )
    )


def create_invite(
    conn: psycopg.Connection,
    *,
    organization_id: str,
    created_by: str,
    role: str = "member",
    label: str = "",
) -> MintedInvite:
    """Mint a link and return the one copy of its secret that will ever exist.

    It cannot make an owner: a link can be forwarded, and ownership includes
    removing everybody else.
    """
    token = secrets.token_urlsafe(32)
    row = conn.execute(
        """INSERT INTO organization_invites
               (id,organization_id,role,label,token_hash,created_by,expires_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            str(uuid.uuid4()),
            organization_id,
            role,
            label.strip(),
            auth.token_hash(token),
            created_by,
            utcnow() + INVITE_TTL,
        ),
    ).fetchone()
    if row is None:  # pragma: no cover - RETURNING cannot be empty here
        raise RuntimeError("invite insert returned no row")
    return MintedInvite(row, token)


def open_invites(conn: psycopg.Connection, organization_id: str) -> list[Row]:
    return list(
        conn.execute(
            f"""SELECT i.*, u.display_name AS invited_by
                  FROM organization_invites i JOIN users u ON u.id = i.created_by
                 WHERE i.organization_id=%s AND {_USABLE}
                 ORDER BY i.created_at DESC""",
            (organization_id,),
        )
    )


def revoke_invite(conn: psycopg.Connection, *, organization_id: str, invite_id: str) -> bool:
    result = conn.execute(
        """UPDATE organization_invites SET revoked_at=now()
            WHERE id=%s AND organization_id=%s AND accepted_at IS NULL AND revoked_at IS NULL""",
        (invite_id, organization_id),
    )
    return bool(result.rowcount)


def find_invite(conn: psycopg.Connection, token: str) -> Row:
    """What a link offers, for the person deciding whether to use it."""
    row = conn.execute(
        f"""SELECT i.*, o.name AS organization, u.display_name AS invited_by
              FROM organization_invites i
              JOIN entities o ON o.id = i.organization_id
              JOIN users u ON u.id = i.created_by
             WHERE i.token_hash=%s AND {_USABLE}""",
        (auth.token_hash(token),),
    ).fetchone()
    if row is None:
        raise InviteUnusable
    return row


def accept_invite(conn: psycopg.Connection, *, token: str, user_id: str) -> str:
    """Spend a link and join. Returns the organization's id.

    The update decides who used it, not the lookup before it. Somebody already
    in keeps the role they have and the link stays unspent: an owner opening a
    link meant for a colleague must not demote themselves.
    """
    organization_id = str(find_invite(conn, token)["organization_id"])
    lock(conn, organization_id)
    if _role(conn, organization_id, user_id) is not None:
        raise AlreadyMember
    spent = conn.execute(
        f"""UPDATE organization_invites i SET accepted_at=now(), accepted_by=%s
             WHERE i.token_hash=%s AND {_USABLE} RETURNING i.role""",
        (user_id, auth.token_hash(token)),
    ).fetchone()
    if spent is None:
        raise InviteUnusable
    entities.set_member(conn, entity_id=organization_id, user_id=user_id, role=str(spent["role"]))
    return organization_id
