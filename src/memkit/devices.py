"""Signing an agent in once, by approving it in a browser.

The machine asks for a login and gets two values. The **device secret** stays
on the machine and is what it later exchanges for a key. The **user code** is
short, because a person reads it on one screen and compares it with another.
Somebody already signed in to the dashboard looks the code up, sees which
machine is asking, and approves it.

The short code alone opens nothing: it only lets a signed-in person say yes, and
the key goes to whoever holds the secret. What it cannot stop is a person being
talked into approving somebody else's machine, so the lookup returns what they
need to notice that.

A key made this way stops working after ninety days without use. An agent that
runs keeps it alive, and a laptop in a drawer does not stay a way in for ever.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from typing import NamedTuple

import psycopg

from . import auth
from .db import Row, utcnow

LOGIN_TTL = timedelta(minutes=10)
POLL_SECONDS = 3
DEVICE_IDLE_DAYS = 90

# No vowels, so a code never spells a word, and no digits or Y to mistake for
# something else. Eight of twenty is about 2.6 * 10^10, against five wrong
# guesses a minute and a ten-minute life.
CODE_ALPHABET = "BCDFGHJKLMNPQRSTVWXZ"
CODE_LENGTH = 8

_WAITING = "approved_at IS NULL AND denied_at IS NULL AND expires_at > now()"


class LoginUnusable(LookupError):
    """Unknown, expired, answered and collected logins are answered alike."""

    def __init__(self) -> None:
        super().__init__("this login has expired or was already used; start again")


class StartedLogin(NamedTuple):
    row: Row
    secret: str
    code: str


class Claim(NamedTuple):
    status: str
    key: auth.MintedKey | None = None
    user_id: str | None = None


def normalize_code(code: str) -> str:
    """What a person typed, without the dash, spaces or case they typed it in."""
    return "".join(character for character in code.upper() if character.isalnum())


def format_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def start(conn: psycopg.Connection, *, name: str, address: str | None) -> StartedLogin:
    """Open a login and return the only copies of its secret and code."""
    # Nobody has signed in yet, so this table is the one a stranger can write
    # to. Finished logins are of no use and are cleared on the way.
    conn.execute("DELETE FROM device_logins WHERE expires_at < now() - interval '1 day'")
    secret = secrets.token_urlsafe(32)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    row = conn.execute(
        """INSERT INTO device_logins (id,secret_hash,code_hash,name,address,expires_at)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            str(uuid.uuid4()),
            auth.token_hash(secret),
            auth.token_hash(code),
            name.strip(),
            auth.as_ip(address),
            utcnow() + LOGIN_TTL,
        ),
    ).fetchone()
    if row is None:  # pragma: no cover - RETURNING cannot be empty here
        raise RuntimeError("device login insert returned no row")
    return StartedLogin(row, secret, format_code(code))


def find(conn: psycopg.Connection, code: str) -> Row:
    """The machine behind a code that is still waiting for an answer."""
    row = conn.execute(
        f"SELECT * FROM device_logins WHERE code_hash=%s AND {_WAITING}",
        (auth.token_hash(normalize_code(code)),),
    ).fetchone()
    if row is None:
        raise LoginUnusable
    return row


def answer(conn: psycopg.Connection, *, code: str, user_id: str, approve: bool) -> Row:
    """Approve or refuse a login. The first answer is the only one."""
    decided = "approved_at=now(), approved_by=%s" if approve else "denied_at=now()"
    args = (user_id,) if approve else ()
    row = conn.execute(
        f"UPDATE device_logins SET {decided} WHERE code_hash=%s AND {_WAITING} RETURNING *",
        (*args, auth.token_hash(normalize_code(code))),
    ).fetchone()
    if row is None:
        raise LoginUnusable
    return row


def claim(conn: psycopg.Connection, secret: str) -> Claim:
    """Exchange the device secret for a key, once.

    The update decides who collects it. Two processes polling with the same
    secret would both read "approved", and each would mint a key.
    """
    hashed = auth.token_hash(secret)
    won = conn.execute(
        """UPDATE device_logins d SET claimed_at=now()
             FROM users u
            WHERE d.secret_hash=%s AND d.approved_at IS NOT NULL AND d.claimed_at IS NULL
              AND d.expires_at > now() AND u.id = d.approved_by AND u.disabled_at IS NULL
        RETURNING d.approved_by, d.name""",
        (hashed,),
    ).fetchone()
    if won is not None:
        user_id = str(won["approved_by"])
        key = auth.mint_api_key(
            conn, user_id=user_id, name=str(won["name"]), idle_days=DEVICE_IDLE_DAYS
        )
        return Claim("approved", key, user_id)
    row = conn.execute(
        "SELECT denied_at FROM device_logins WHERE secret_hash=%s AND expires_at > now()"
        " AND approved_at IS NULL",
        (hashed,),
    ).fetchone()
    if row is None:
        raise LoginUnusable
    return Claim("denied" if row["denied_at"] is not None else "pending")
