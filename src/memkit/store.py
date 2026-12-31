"""Authoritative writes: evidence, memories, revisions, and index handoff.

Every write here is scope-addressed. A memory belongs to exactly one scope --
the entity whose space holds it -- and authorization is a predicate on that
column, never on configuration. Functions that mutate an existing row take the
set of scopes the caller may write to, so a handler cannot lose the check by
forgetting to pass an owner: with no scopes, nothing is writable.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from qdrant_client import QdrantClient

from . import (
    eligibility,
    entities,
    filters,
    maintenance,
    outbox,
    provenance,
    security,
    temporal,
    vectors,
)
from .db import Row, advisory_lock, as_datetime, iso, utcnow
from .embed import Embedder
from .limits import MAX_MEMORY_CHARS, MAX_MESSAGE_CHARS, MIN_INDEX_CHARS
from .principal import ScopeForbidden, require_subject_fits

REVIEW_STATUSES = frozenset({"pending", "confirmed", "declined"})


class _Unchanged:
    pass


_UNCHANGED = _Unchanged()


def memory_identity(row: Row | dict[str, Any]) -> tuple:
    """Fields that must agree before two claims can share an identity."""
    return (
        str(row["scope_id"]),
        str(row["subject_id"]) if row.get("subject_id") else None,
        str(row["kind"]),
        json.dumps(row.get("context") or {}, sort_keys=True),
        iso(row.get("valid_until")),
        str(row["source_role"]),
    )


class SessionNotAvailable(LookupError):
    """This session is not the caller's to write into.

    Deliberately not distinguished from "no such session" at the boundary: a
    different answer for a session that exists would let anyone enumerate other
    people's conversation ids.
    """


def require_scope_write(conn: psycopg.Connection, *, user_id: str, scope_id: str) -> None:
    """Reauthorize delayed/session writes and hold permission through commit.

    Call inside the write transaction. Shared row locks make concurrent disable,
    archive, membership removal or downgrade wait until this write completes.
    The rule is the one `entities.visible_to` states; only the locks differ.
    """
    scope = conn.execute(
        """SELECT e.id,e.visibility,root.id AS root_id,root.kind AS root_kind,
                  root.user_id AS root_user_id
             FROM entities e JOIN entities root ON root.id=e.workspace_id
             JOIN users u ON u.id=%s
            WHERE e.id=%s AND e.archived_at IS NULL AND root.archived_at IS NULL
              AND u.disabled_at IS NULL
              FOR SHARE OF e,root,u""",
        (user_id, scope_id),
    ).fetchone()
    if scope is None:
        raise ScopeForbidden(scope_id)
    if str(scope["root_user_id"]) == user_id:
        return
    if scope["root_kind"] != "team":
        raise ScopeForbidden(scope_id)
    roles = {
        str(row["entity_id"]): row["role"]
        for row in conn.execute(
            """SELECT entity_id,role FROM memberships
                WHERE user_id=%s AND entity_id IN (%s,%s) FOR SHARE""",
            (user_id, scope["root_id"], scope["id"]),
        )
    }
    if roles.get(str(scope["root_id"])) not in entities.WRITER_ROLES:
        raise ScopeForbidden(scope_id)
    if scope["id"] == scope["root_id"]:
        return
    own_role = roles.get(str(scope["id"]))
    if own_role is None and scope["visibility"] == "team":
        return
    if own_role not in entities.WRITER_ROLES:
        raise ScopeForbidden(scope_id)


def content_hash(text: str) -> str:
    """Identity of a claim's wording, for exact-duplicate rejection.

    Case-folded with runs of whitespace collapsed, so the same sentence written
    twice with different spacing is one claim. Anything looser belongs to
    semantic dedup, which is a measured threshold rather than an equality.
    """
    return hashlib.sha256(re.sub(r"\s+", " ", text).strip().casefold().encode()).hexdigest()


def _returned(row: Row | None, what: str) -> Row:
    """Narrow a RETURNING result, which cannot be empty after a successful write.

    A helper rather than an assertion so the failure survives `python -O` and
    reads as what it is: the database not returning a row it was asked for.
    """
    if row is None:  # pragma: no cover - would mean the server broke its contract
        raise RuntimeError(f"{what} returned no row")
    return row


def _session(
    conn: psycopg.Connection,
    *,
    session_id: str,
    user_id: str,
    scope_id: str,
    agent_id: str,
    started_at: datetime,
    context: dict[str, Any] | None,
    strict_scope: bool = False,
) -> Row:
    """Create the session on first sight; never move it afterwards.

    User, scope and agent are fixed when a session begins. A later event
    claiming a different one is a bug or an attack, and silently re-pointing
    the session would move every fact extracted from it.
    """
    row = conn.execute(
        """INSERT INTO sessions (id,user_id,scope_id,agent_id,started_at,context)
           VALUES (%s,%s,%s,%s,%s,%s)
           ON CONFLICT (id) DO NOTHING
           RETURNING *""",
        (session_id, user_id, scope_id, agent_id, started_at, Jsonb(context or {})),
    ).fetchone()
    if row is not None:
        require_scope_write(conn, user_id=user_id, scope_id=str(row["scope_id"]))
        return row
    existing = conn.execute("SELECT * FROM sessions WHERE id=%s", (session_id,)).fetchone()
    if existing is None:  # pragma: no cover - only under concurrent deletion
        raise RuntimeError(f"session vanished during creation: {session_id}")
    if str(existing["user_id"]) != str(user_id):
        raise SessionNotAvailable(session_id)
    if existing["agent_id"] != agent_id:
        raise ValueError("session belongs to another agent")
    require_scope_write(conn, user_id=user_id, scope_id=str(existing["scope_id"]))
    if strict_scope and str(existing["scope_id"]) != scope_id:
        raise ValueError("session belongs to another scope")
    return existing


# Raw passages are user turns unless an instance opts in to assistant turns
# too (decisions/0082). Tool output is never indexed.
USER_ONLY: tuple[str, ...] = ("user",)
WITH_ASSISTANT: tuple[str, ...] = ("user", "assistant")


def index_roles_for(index_assistant_turns: bool) -> tuple[str, ...]:
    return WITH_ASSISTANT if index_assistant_turns else USER_ONLY


def raw_indexable(role: str, text: str, index_roles: Sequence[str] = USER_ONLY) -> bool:
    """Whether a stored turn becomes a raw passage. One predicate for every path."""
    return role in index_roles and len(text) >= MIN_INDEX_CHARS


@maintenance.write_transaction
def add_message(
    conn: psycopg.Connection,
    *,
    session_id: str,
    user_id: str,
    scope_id: str,
    agent_id: str,
    role: str,
    content: str,
    created_at: datetime | str | None = None,
    external_source: str | None = None,
    external_id: str | None = None,
    context: dict[str, Any] | None = None,
    strict_scope: bool = False,
    index_roles: Sequence[str] = USER_ONLY,
) -> tuple[int, bool, bool]:
    """Persist redacted evidence and enqueue raw indexing in one transaction.

    `index_roles` names the roles whose turns become raw passages; callers pass
    `index_roles_for(settings.index_assistant_turns)` (decisions/0082).
    """
    content = security.strip_injected(content).strip()
    if not content:
        raise ValueError("message content is blank")
    if len(content) > MAX_MESSAGE_CHARS:
        raise ValueError(f"message content exceeds {MAX_MESSAGE_CHARS} characters")
    if role not in {"user", "assistant", "tool"}:
        raise ValueError("invalid message role")
    cleaned = security.redact(content)
    context, context_redactions = security.redact_value(context or {})
    now = as_datetime(created_at) or utcnow()
    session = _session(
        conn,
        session_id=session_id,
        user_id=user_id,
        scope_id=scope_id,
        agent_id=agent_id,
        started_at=now,
        context=context,
        strict_scope=strict_scope,
    )

    if external_id is not None:
        # Idempotency is per user: two people on one machine would otherwise
        # collide on the same transcript line ids.
        row = conn.execute(
            """SELECT m.*,s.scope_id,s.agent_id FROM messages m
                 JOIN sessions s ON s.id=m.session_id
                WHERE m.user_id=%s AND m.external_source IS NOT DISTINCT FROM %s
                  AND m.external_id=%s""",
            (user_id, external_source, external_id),
        ).fetchone()
        if row is not None:
            if raw_indexable(str(row["role"]), str(row["content"]), index_roles):
                outbox.ensure_pending(
                    conn,
                    collection=vectors.RAW,
                    entity_id=int(row["id"]),
                    operation="upsert",
                    payload=raw_payload(row),
                )
            return int(row["id"]), True, bool(row["redacted"])

    row = conn.execute(
        """INSERT INTO messages
           (session_id,user_id,role,content,created_at,external_source,external_id,
            context,redacted)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING *""",
        (
            session_id,
            user_id,
            role,
            cleaned.text,
            now,
            external_source,
            external_id,
            Jsonb(context),
            bool(cleaned.redacted or context_redactions > 0),
        ),
    ).fetchone()
    row = _returned(row, "message insert")
    message_id = int(row["id"])
    if raw_indexable(role, cleaned.text, index_roles):
        outbox.enqueue(
            conn,
            collection=vectors.RAW,
            entity_id=message_id,
            operation="upsert",
            payload=raw_payload(
                {**dict(row), "scope_id": session["scope_id"], "agent_id": agent_id}
            ),
        )
    return message_id, False, cleaned.redacted


def raw_payload(row: Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    return {
        "user_id": str(data["user_id"]),
        "scope_id": str(data["scope_id"]) if data.get("scope_id") else None,
        "agent_id": data.get("agent_id"),
        "session_id": data["session_id"],
        "role": data["role"],
        "text": data["content"],
        "context": data.get("context") or {},
        "created_at": iso(data["created_at"]),
        "message_id": int(data["id"]),
        "redacted": bool(data.get("redacted", False)),
    }


def raw_search_rows(
    conn: psycopg.Connection,
    client: QdrantClient,
    *,
    vector: list[float],
    scope_ids: Sequence[str],
    limit: int,
    expression: dict[str, Any] | None = None,
    kinds: list[str] | None = None,
    roles: Sequence[str] = USER_ONLY,
) -> list[dict[str, Any]]:
    """Resolve raw index proposals to currently authorized evidence rows.

    `roles` is what the caller's retrieval policy trusts: assistant passages
    are returned only to a policy that admits the assistant role.
    """
    filters.validate(expression)
    if not scope_ids or (kinds and "evidence" not in kinds):
        return []
    predicate, parameters = eligibility.filter_sql(expression)
    scores: dict[int, float] = {}
    selected: dict[int, dict[str, Any]] = {}
    candidate_limit = max(50, limit * 3)
    for _ in range(4):
        hits = vectors.search(
            client,
            vectors.RAW,
            vector,
            limit=candidate_limit,
            must=[
                vectors.keyword("scope_id", list(scope_ids)),
                vectors.keyword("role", list(roles)),
                *eligibility.vector_filters(expression, raw=True),
            ],
            exclude_ids=list(scores) or None,
        )
        fresh = {}
        for hit in hits:
            try:
                message_id = int(hit.id)
            except (TypeError, ValueError):
                continue
            if message_id not in scores:
                fresh[message_id] = float(hit.score)
        if not fresh:
            break
        scores.update(fresh)
        rows = conn.execute(
            f"""SELECT * FROM (
                SELECT evidence.*,session.scope_id,session.agent_id,
                       scope.name AS scope_name,scope.slug AS scope_slug,
                       'evidence'::text AS kind,'[]'::jsonb AS tags,NULL::uuid AS subject_id
                  FROM messages evidence JOIN sessions session ON session.id=evidence.session_id
                  JOIN entities scope ON scope.id=session.scope_id
                 WHERE evidence.id=ANY(%s) AND session.scope_id=ANY(%s)
                   AND evidence.role=ANY(%s)
            ) m WHERE {predicate}""",
            (
                list(fresh),
                [uuid.UUID(str(scope)) for scope in scope_ids],
                list(roles),
                *parameters,
            ),
        ).fetchall()
        selected.update(
            (int(row["id"]), {**row, "similarity": scores[int(row["id"])]}) for row in rows
        )
        if len(hits) < candidate_limit or len(selected) >= limit:
            break
    return sorted(selected.values(), key=lambda row: (-row["similarity"], int(row["id"])))[:limit]


def search_raw(
    conn: psycopg.Connection,
    client: QdrantClient,
    embedder: Embedder,
    *,
    query: str,
    scope_ids: Sequence[str],
    limit: int = 30,
    vector: list[float] | None = None,
    expression: dict[str, Any] | None = None,
    kinds: list[str] | None = None,
    roles: Sequence[str] = USER_ONLY,
) -> list[dict[str, Any]]:
    """Semantic search over retained turns of `roles`, within the caller's scopes."""
    if not scope_ids or (kinds and "evidence" not in kinds):
        return []
    vector = vector if vector is not None else embedder.encode_one(query)
    return [
        {
            "message_id": int(row["id"]),
            "text": row["content"],
            "similarity": round(row["similarity"], 4),
            "context": dict(row["context"] or {}),
            "session_id": row["session_id"],
            "created_at": iso(row["created_at"]),
            "source_role": row["role"],
            "scope": row["scope_name"],
        }
        for row in raw_search_rows(
            conn,
            client,
            vector=vector,
            scope_ids=scope_ids,
            limit=limit,
            expression=expression,
            kinds=kinds,
            roles=roles,
        )
    ]


def evidence_rows(
    conn: psycopg.Connection,
    memory_ids: list[str],
    *,
    scope_ids: Sequence[str] | None = None,
) -> list[Row]:
    """Load citation lineage once for current context and historical inspection.

    Legacy spans remain unversioned. They can accompany unchanged legacy claims,
    but are never assigned to new wording after a correction.
    """
    return conn.execute(
        """SELECT e.memory_id,e.message_id,e.start_char,e.end_char,e.excerpt_sha256,
                  m.content,m.role,m.created_at, linked.revision,
                  ARRAY(SELECT lineage.revision FROM memory_revision_evidence lineage
                         WHERE lineage.memory_id=e.memory_id AND lineage.message_id=e.message_id
                           AND lineage.start_char=e.start_char AND lineage.end_char=e.end_char
                         ORDER BY lineage.revision) AS supported_revisions,
                  (linked.revision IS NOT NULL OR (
                      NOT EXISTS (SELECT 1 FROM memory_revision_evidence lineage
                                   WHERE lineage.memory_id=e.memory_id)
                      AND NOT EXISTS (SELECT 1 FROM memory_revisions old
                                       WHERE old.memory_id=e.memory_id AND old.text<>current.text)
                  )) AS current_evidence
             FROM memory_evidence e JOIN messages m ON m.id=e.message_id
             JOIN sessions s ON s.id=m.session_id
             JOIN memories current ON current.id=e.memory_id
             LEFT JOIN memory_revision_evidence linked
               ON linked.memory_id=e.memory_id AND linked.revision=current.revision
              AND linked.message_id=e.message_id AND linked.start_char=e.start_char
              AND linked.end_char=e.end_char
            WHERE e.memory_id = ANY(%s)
              AND (%s::uuid[] IS NULL OR s.scope_id=ANY(%s::uuid[]))
            ORDER BY e.memory_id,e.message_id DESC,e.start_char""",
        (
            [uuid.UUID(str(mid)) for mid in memory_ids],
            [uuid.UUID(str(s)) for s in scope_ids] if scope_ids is not None else None,
            [uuid.UUID(str(s)) for s in scope_ids] if scope_ids is not None else None,
        ),
    ).fetchall()


def surrounding(text: str, start: int, end: int, chars: int) -> tuple[int, int]:
    """A window of about `chars` characters around a span, on word boundaries.

    The cited span is the smallest sufficient quote, which is right for
    verifying a claim and wrong for answering a question about it: "the
    Lisbon half marathon" loses the finishing time said in the same breath.
    The window is the source chunk around the citation, never cut mid-word.
    """
    if chars <= 0 or (start == 0 and end >= len(text)):
        return start, end
    extra = max(0, chars - (end - start)) // 2
    lo = max(0, start - extra)
    hi = min(len(text), end + extra)
    if lo > 0:
        space = text.find(" ", lo, start)
        lo = space + 1 if space >= 0 else lo
    if hi < len(text):
        space = text.rfind(" ", end, hi)
        hi = space if space >= 0 else hi
    return lo, hi


def evidence_excerpts(
    conn: psycopg.Connection,
    memory_ids: list[str],
    *,
    per_memory: int = 3,
    scope_ids: Sequence[str] | None = None,
    context_chars: int = 0,
) -> dict[str, list[dict[str, Any]]]:
    """Verbatim source spans for search results — search facts, return evidence.

    An atomic memory embeds precisely but is lossy; the cited span carries the
    detail. Every span is re-sliced from the retained message and verified
    against `excerpt_sha256` before leaving the store — the hash was written
    for exactly this moment, and a mismatch (edited row, drifted offset) drops
    the span rather than returning corrupted evidence as if it were verbatim.
    """
    if not memory_ids:
        return {}
    rows = evidence_rows(conn, memory_ids, scope_ids=scope_ids)
    excerpts: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not row["current_evidence"]:
            continue
        bucket = excerpts.setdefault(str(row["memory_id"]), [])
        if len(bucket) >= per_memory:
            continue
        excerpt = str(row["content"])[row["start_char"] : row["end_char"]]
        if hashlib.sha256(excerpt.encode()).hexdigest() != row["excerpt_sha256"]:
            continue
        item = {
            "message_id": int(row["message_id"]),
            "excerpt": excerpt,
            "role": row["role"],
            "created_at": iso(row["created_at"]),
            "revision": row["revision"],
            "evidence_status": "current" if row["revision"] else "legacy_unversioned",
        }
        if context_chars > 0:
            content = str(row["content"])
            lo, hi = surrounding(content, row["start_char"], row["end_char"], context_chars)
            if (lo, hi) != (row["start_char"], row["end_char"]):
                item["context"] = content[lo:hi]
                item["context_start"] = lo
                item["context_end"] = hi
        bucket.append(item)
    return excerpts


def record_retrieval(conn: psycopg.Connection, memory_ids: list[str]) -> None:
    if not memory_ids:
        return
    conn.execute(
        """UPDATE memories SET last_retrieved_at=now(),retrieval_count=retrieval_count+1
            WHERE id = ANY(%s)""",
        ([uuid.UUID(str(mid)) for mid in memory_ids],),
    )


def record_feedback(
    conn: psycopg.Connection,
    *,
    memory_id: str,
    query_hash: str,
    useful: bool | None,
    correct: bool | None,
) -> None:
    conn.execute(
        """INSERT INTO retrieval_feedback (memory_id,query_hash,useful,correct)
           VALUES (%s,%s,%s,%s)""",
        (memory_id, query_hash, useful, correct),
    )


@maintenance.write_transaction
def find_duplicate(
    conn: psycopg.Connection,
    *,
    scope_id: str,
    text: str,
    kind: str,
    context: dict[str, Any] | None = None,
    subject_id: str | None = None,
    valid_until: datetime | str | None = None,
    source_role: str = provenance.DEFAULT_ROLE,
) -> Row | None:
    """An active memory in this scope that already says exactly this.

    Exact identity only, and scoped: the same sentence in two scopes is two
    facts, because one may be shared and the other private.
    """
    cleaned_context = security.redact_value(context or {})[0]
    hashed = content_hash(security.redact(text).text)
    identity = memory_identity(
        {
            "scope_id": scope_id,
            "subject_id": subject_id,
            "kind": kind.strip(),
            "context": cleaned_context,
            "valid_until": valid_until,
            "source_role": source_role,
        }
    )
    advisory_lock(
        conn,
        "memory-identity:"
        + hashlib.sha256(json.dumps([identity, hashed], sort_keys=True).encode()).hexdigest(),
    )
    return conn.execute(
        """SELECT * FROM memories
            WHERE scope_id=%s AND status='active' AND content_hash=%s
              AND kind=%s AND context=%s
              AND subject_id IS NOT DISTINCT FROM %s::uuid
              AND valid_until IS NOT DISTINCT FROM %s::timestamptz
              AND (valid_until IS NULL OR valid_until > now())
              AND source_role=%s
            ORDER BY created_at LIMIT 1""",
        (
            scope_id,
            hashed,
            kind.strip(),
            Jsonb(cleaned_context),
            subject_id,
            as_datetime(valid_until),
            source_role,
        ),
    ).fetchone()


@maintenance.write_transaction
def add_memory(
    conn: psycopg.Connection,
    *,
    scope_id: str,
    author_id: str,
    text: str,
    kind: str,
    subject_id: str | None = None,
    context: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    agent_id: str | None = None,
    importance: float = 0.6,
    confidence: float = 0.9,
    extraction_version: str = "manual",
    judge_run_id: int | None = None,
    valid_until: datetime | str | None = None,
    source_role: str = provenance.DEFAULT_ROLE,
    review_status: str = "pending",
    memory_id: str | None = None,
    document_date: datetime | str | None = None,
    event_dates: Sequence[str] | None = None,
    is_static: bool = False,
    source_count: int = 1,
) -> str:
    """Insert one authoritative memory and enqueue its index operation.

    `review_status` defaults to pending because most writes are automatic: the
    fact is usable immediately and a human confirms or deletes it later. A
    caller storing a user's own explicit statement passes `confirmed`.

    `document_date` is when the claim was said -- the cited message's time on
    the extraction path, now for a manual save. `event_dates` are when the
    thing it describes happened, already absolute; invalid entries are dropped
    rather than guessed at.
    """
    text = text.strip()
    kind = kind.strip()
    if not text:
        raise ValueError("memory text is blank")
    if len(text) > MAX_MEMORY_CHARS:
        raise ValueError(f"memory text exceeds {MAX_MEMORY_CHARS} characters")
    if not kind or len(kind) > 64:
        raise ValueError("memory kind must contain 1–64 characters")
    if review_status not in REVIEW_STATUSES:
        raise ValueError(f"unknown review status: {review_status!r}")
    provenance.validate(source_role)
    require_subject_fits(conn, scope_id=scope_id, subject_id=subject_id)
    cleaned = security.redact(text)
    context, context_redactions = security.redact_value(context or {})
    tags, tag_redactions = security.redact_value(tags or [])
    memory_id = memory_id or str(uuid.uuid4())
    now = utcnow()
    events = temporal.normalize_event_dates(event_dates)
    event_start, event_end = temporal.interval(events)
    row = conn.execute(
        """INSERT INTO memories
           (id,scope_id,subject_id,author_id,agent_id,kind,text,importance,confidence,
            status,valid_from,valid_until,created_at,updated_at,extraction_version,
            judge_run_id,source_role,review_status,content_hash,context,tags,redacted,
            document_date,event_dates,event_start,event_end,is_static,source_count)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'active',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                   %s,%s,%s,%s,%s,%s)
           RETURNING *""",
        (
            memory_id,
            scope_id,
            subject_id,
            author_id,
            agent_id,
            kind,
            cleaned.text,
            importance,
            confidence,
            now,
            as_datetime(valid_until),
            now,
            now,
            extraction_version,
            judge_run_id,
            source_role,
            review_status,
            content_hash(cleaned.text),
            Jsonb(context),
            Jsonb(tags),
            bool(cleaned.redacted or context_redactions > 0 or tag_redactions > 0),
            as_datetime(document_date) or now,
            Jsonb(events),
            event_start,
            event_end,
            bool(is_static),
            max(1, int(source_count)),
        ),
    ).fetchone()
    row = _returned(row, "memory insert")
    append_memory_revision(conn, row)
    outbox.enqueue(
        conn,
        collection=vectors.MEMORIES,
        entity_id=memory_id,
        operation="upsert",
        payload=mem_payload(row),
    )
    return memory_id


def append_memory_revision(conn: psycopg.Connection, row: Row) -> None:
    conn.execute(
        """INSERT INTO memory_revisions
           (memory_id,revision,scope_id,subject_id,author_id,kind,text,importance,
            confidence,status,superseded_by,valid_until,extraction_version,judge_run_id,
            source_role,review_status,context,tags,redacted,created_at,
            document_date,event_dates,is_static)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (memory_id,revision) DO NOTHING""",
        (
            row["id"],
            row["revision"],
            row["scope_id"],
            row["subject_id"],
            row["author_id"],
            row["kind"],
            row["text"],
            row["importance"],
            row["confidence"],
            row["status"],
            row["superseded_by"],
            row["valid_until"],
            row["extraction_version"],
            row["judge_run_id"],
            row["source_role"],
            row["review_status"],
            Jsonb(row["context"]),
            Jsonb(row["tags"]),
            row["redacted"],
            row["updated_at"],
            row.get("document_date"),
            Jsonb(list(row.get("event_dates") or [])),
            bool(row.get("is_static", False)),
        ),
    )
    # Metadata-only revisions retain the evidence of the unchanged wording.
    # A rewritten claim must receive its own supporting citations.
    if int(row["revision"]) > 1:
        conn.execute(
            """INSERT INTO memory_revision_evidence
               (memory_id,revision,message_id,start_char,end_char)
               SELECT e.memory_id,%s,e.message_id,e.start_char,e.end_char
                 FROM memory_revision_evidence e
                 JOIN memory_revisions previous
                   ON previous.memory_id=e.memory_id AND previous.revision=e.revision
                WHERE e.memory_id=%s AND e.revision=%s AND previous.text=%s
               ON CONFLICT DO NOTHING""",
            (row["revision"], row["id"], int(row["revision"]) - 1, row["text"]),
        )


def _load_for_write(conn: psycopg.Connection, *, memory_id: str, scopes: Sequence[str]) -> Row:
    """The row, if the caller may write to its scope. KeyError otherwise.

    KeyError rather than a distinct permission error on purpose: a memory in a
    scope the caller cannot reach must be indistinguishable from one that does
    not exist, or the API becomes an existence oracle for other people's facts.
    A scope named *explicitly* in a request is a 403 instead -- see principal.
    """
    row = conn.execute(
        "SELECT * FROM memories WHERE id=%s AND scope_id = ANY(%s)",
        (memory_id, [uuid.UUID(str(scope)) for scope in scopes]),
    ).fetchone()
    if row is None:
        raise KeyError(memory_id)
    return row


@maintenance.write_transaction
def update_memory(
    conn: psycopg.Connection,
    *,
    memory_id: str,
    scopes: Sequence[str],
    expected_revision: int,
    text: str,
    kind: str,
    context: dict[str, Any],
    tags: list[str],
    importance: float,
    confidence: float,
    valid_until: datetime | str | None,
    subject_id: str | object | None = _UNCHANGED,
    scope_id: str | None = None,
    extraction_version: str | None = None,
    judge_run_id: int | None = None,
    source_role: str | None = None,
    review_status: str | None = None,
    event_dates: Sequence[str] | _Unchanged | None = _UNCHANGED,
    is_static: bool | None = None,
    document_date: datetime | str | None = None,
) -> Row:
    """Atomically replace mutable memory fields and append one immutable revision.

    Temporal fields keep their stored values unless given: a correction that
    says nothing about when something happened must not erase that it did.
    """
    text = text.strip()
    kind = kind.strip()
    if not text or len(text) > MAX_MEMORY_CHARS:
        raise ValueError("memory text must contain 1–2000 characters")
    if not kind or len(kind) > 64:
        raise ValueError("memory kind must contain 1–64 characters")
    if review_status is not None and review_status not in REVIEW_STATUSES:
        raise ValueError(f"unknown review status: {review_status!r}")
    cleaned = security.redact(text)
    context, context_redactions = security.redact_value(context)
    tags, tag_redactions = security.redact_value(tags)
    current = _load_for_write(conn, memory_id=memory_id, scopes=scopes)
    next_subject = current["subject_id"] if isinstance(subject_id, _Unchanged) else subject_id
    next_scope = scope_id or str(current["scope_id"])
    if next_scope != str(current["scope_id"]) or str(next_subject) != str(current["subject_id"]):
        # Moving either end is a new statement about who may learn what. An
        # edit that moves neither keeps a fact about someone who has since left.
        require_subject_fits(
            conn, scope_id=next_scope, subject_id=str(next_subject) if next_subject else None
        )
    next_source_role = source_role or str(current["source_role"])
    provenance.validate(next_source_role)
    events = (
        list(current["event_dates"] or [])
        if isinstance(event_dates, _Unchanged)
        else temporal.normalize_event_dates(event_dates)
    )
    event_start, event_end = temporal.interval(events)
    changed = conn.execute(
        """UPDATE memories
              SET text=%s,kind=%s,importance=%s,confidence=%s,context=%s,tags=%s,
                  valid_until=%s,updated_at=%s,revision=revision+1,extraction_version=%s,
                  judge_run_id=%s,source_role=%s,review_status=%s,content_hash=%s,
                  subject_id=%s,scope_id=%s,redacted=%s,event_dates=%s,event_start=%s,
                  event_end=%s,is_static=%s,document_date=%s
            WHERE id=%s AND revision=%s""",
        (
            cleaned.text,
            kind,
            importance,
            confidence,
            Jsonb(context),
            Jsonb(tags),
            as_datetime(valid_until),
            utcnow(),
            extraction_version or current["extraction_version"],
            judge_run_id if judge_run_id is not None else current["judge_run_id"],
            next_source_role,
            review_status or current["review_status"],
            content_hash(cleaned.text),
            current["subject_id"] if subject_id is _UNCHANGED else subject_id,
            scope_id or current["scope_id"],
            bool(
                cleaned.redacted
                or context_redactions > 0
                or tag_redactions > 0
                or (bool(current["redacted"]) and cleaned.text == current["text"])
            ),
            Jsonb(events),
            event_start,
            event_end,
            bool(current["is_static"]) if is_static is None else bool(is_static),
            as_datetime(document_date) or current["document_date"],
            memory_id,
            expected_revision,
        ),
    ).rowcount
    if not changed:
        raise RuntimeError("memory revision conflict")
    saved = _returned(
        conn.execute("SELECT * FROM memories WHERE id=%s", (memory_id,)).fetchone(),
        "memory reload",
    )
    append_memory_revision(conn, saved)
    outbox.enqueue(
        conn,
        collection=vectors.MEMORIES,
        entity_id=memory_id,
        operation="upsert",
        payload=mem_payload(saved),
    )
    return saved


@maintenance.write_transaction
def set_memory_status(
    conn: psycopg.Connection,
    *,
    memory_id: str,
    scopes: Sequence[str],
    status: str,
    expected_revision: int | None = None,
    superseded_by: str | None = None,
    forget_reason: str | None = None,
    valid_until: datetime | str | _Unchanged | None = _UNCHANGED,
) -> Row:
    current = _load_for_write(conn, memory_id=memory_id, scopes=scopes)
    revision = int(current["revision"])
    if expected_revision is not None and revision != expected_revision:
        raise RuntimeError("memory revision conflict")
    if status == "active" and current["status"] == "superseded":
        # Undoing a supersession: `supersede` ended the claim's validity at the
        # replacement's date and linked the two. Restoring only the status left
        # it expired -- invisible everywhere -- and still listed as replaced.
        conn.execute(
            "DELETE FROM memory_relations WHERE to_id=%s AND relation='updates'", (memory_id,)
        )
        if isinstance(valid_until, _Unchanged):
            before = conn.execute(
                """SELECT valid_until FROM memory_revisions
                    WHERE memory_id=%s AND revision<%s AND status<>'superseded'
                    ORDER BY revision DESC LIMIT 1""",
                (memory_id, revision),
            ).fetchone()
            valid_until = before["valid_until"] if before else None
    reason = (forget_reason or "").strip()[:500] or None
    changed = conn.execute(
        """UPDATE memories SET status=%s,superseded_by=%s,updated_at=%s,revision=revision+1,
                  forget_reason=%s,valid_until=%s
             WHERE id=%s AND revision=%s""",
        (
            status,
            superseded_by,
            utcnow(),
            reason if status != "active" else None,
            current["valid_until"]
            if isinstance(valid_until, _Unchanged)
            else as_datetime(valid_until),
            memory_id,
            revision,
        ),
    ).rowcount
    if not changed:
        raise RuntimeError("memory revision conflict")
    saved = _returned(
        conn.execute("SELECT * FROM memories WHERE id=%s", (memory_id,)).fetchone(),
        "memory reload",
    )
    append_memory_revision(conn, saved)
    outbox.enqueue(
        conn,
        collection=vectors.MEMORIES,
        entity_id=memory_id,
        operation="delete" if status != "active" else "upsert",
        payload=(
            {"scope_id": str(saved["scope_id"])} if status != "active" else mem_payload(saved)
        ),
    )
    return saved


@maintenance.write_transaction
def set_review_status(
    conn: psycopg.Connection,
    *,
    memory_id: str,
    scopes: Sequence[str],
    review_status: str,
    reviewed_by: str,
    expected_revision: int | None = None,
) -> Row:
    """Confirm or decline a memory.

    Declining archives it in the same step: a fact a human has rejected must
    stop being retrieved, and keeping it active with a label would mean the
    label had no effect. Confirming re-activates, so a decline is reversible
    from the dashboard rather than only from the revision history.
    """
    if review_status not in REVIEW_STATUSES:
        raise ValueError(f"unknown review status: {review_status!r}")
    current = _load_for_write(conn, memory_id=memory_id, scopes=scopes)
    revision = int(current["revision"])
    if expected_revision is not None and revision != expected_revision:
        raise RuntimeError("memory revision conflict")
    status = "archived" if review_status == "declined" else "active"
    changed = conn.execute(
        """UPDATE memories
              SET review_status=%s,reviewed_by=%s,reviewed_at=now(),status=%s,
                  updated_at=%s,revision=revision+1
            WHERE id=%s AND revision=%s""",
        (review_status, reviewed_by, status, utcnow(), memory_id, revision),
    ).rowcount
    if not changed:
        raise RuntimeError("memory revision conflict")
    saved = _returned(
        conn.execute("SELECT * FROM memories WHERE id=%s", (memory_id,)).fetchone(),
        "memory reload",
    )
    append_memory_revision(conn, saved)
    outbox.enqueue(
        conn,
        collection=vectors.MEMORIES,
        entity_id=memory_id,
        operation="upsert" if status == "active" else "delete",
        payload=(
            mem_payload(saved) if status == "active" else {"scope_id": str(saved["scope_id"])}
        ),
    )
    return saved


def mem_payload(row: Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    return {
        "scope_id": str(data["scope_id"]),
        "subject_id": str(data["subject_id"]) if data.get("subject_id") else None,
        "author_id": str(data["author_id"]),
        "agent_id": data.get("agent_id"),
        "kind": data["kind"],
        "text": data["text"],
        "importance": float(data["importance"]),
        "confidence": float(data["confidence"]),
        "status": data["status"],
        "source_role": data["source_role"],
        "review_status": data.get("review_status", "pending"),
        "context": data.get("context") or {},
        "tags": data.get("tags") or [],
        "valid_until": iso(data.get("valid_until")),
        "created_at": iso(data.get("created_at")),
        "updated_at": iso(data.get("updated_at")),
        "revision": int(data.get("revision", 1)),
        "redacted": bool(data.get("redacted", False)),
        "document_date": iso(data.get("document_date")),
        "event_start": iso(data.get("event_start")),
        "event_end": iso(data.get("event_end")),
        "is_static": bool(data.get("is_static", False)),
    }


def memory_active(row: Row | dict[str, Any], *, now: datetime | None = None) -> bool:
    """Active and not expired.

    Review status is deliberately not part of this: an unconfirmed memory is
    live and retrievable, because a fact nobody has got round to confirming is
    still the best thing we know.
    """
    data = dict(row)
    if data["status"] != "active":
        return False
    valid_until = data.get("valid_until")
    if not valid_until:
        return True
    expiry = as_datetime(valid_until)
    if expiry is None:
        return False
    return expiry > (now or datetime.now(UTC))


# ---------------------------------------------------------------------------
# The memory graph: updates, extends, derives (decisions/0076)
# ---------------------------------------------------------------------------

RELATIONS = frozenset({"updates", "extends", "derives"})


@maintenance.write_transaction
def add_relation(
    conn: psycopg.Connection,
    *,
    from_id: str,
    to_id: str,
    relation: str,
    judge_run_id: int | None = None,
) -> bool:
    """Link two memories. Both must live in one scope; returns whether it is new.

    Same-scope is the invariant that keeps the graph from becoming a leak: an
    edge is only ever followed on behalf of a caller who can already read both
    ends, and erasing a scope removes every edge touching it by cascade.
    """
    if relation not in RELATIONS:
        raise ValueError(f"unknown relation: {relation!r}")
    if from_id == to_id:
        raise ValueError("a memory cannot relate to itself")
    rows = conn.execute(
        "SELECT id,scope_id FROM memories WHERE id = ANY(%s)",
        ([uuid.UUID(str(from_id)), uuid.UUID(str(to_id))],),
    ).fetchall()
    scopes = {str(row["scope_id"]) for row in rows}
    if len(rows) != 2 or len(scopes) != 1:
        raise ValueError("related memories must exist in one scope")
    inserted = conn.execute(
        """INSERT INTO memory_relations (from_id,to_id,relation,judge_run_id)
           VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (from_id, to_id, relation, judge_run_id),
    ).rowcount
    return bool(inserted)


def relations_for(
    conn: psycopg.Connection,
    memory_ids: Sequence[str],
    *,
    scope_ids: Sequence[str],
) -> list[Row]:
    """Edges touching these memories whose far end the caller may read.

    Both ends are re-checked against `scope_ids` on every read, so an edge can
    never be the path by which a memory from an unreadable scope is revealed.
    """
    if not memory_ids or not scope_ids:
        return []
    ids = [uuid.UUID(str(mid)) for mid in memory_ids]
    scopes = [uuid.UUID(str(scope)) for scope in scope_ids]
    return conn.execute(
        """SELECT r.from_id,r.to_id,r.relation,r.created_at
             FROM memory_relations r
             JOIN memories a ON a.id = r.from_id
             JOIN memories b ON b.id = r.to_id
            WHERE (r.from_id = ANY(%s) OR r.to_id = ANY(%s))
              AND a.scope_id = ANY(%s) AND b.scope_id = ANY(%s)
            ORDER BY r.created_at, r.from_id, r.to_id""",
        (ids, ids, scopes, scopes),
    ).fetchall()


def history_of(
    conn: psycopg.Connection,
    memory_id: str,
    *,
    scope_ids: Sequence[str],
    limit: int = 5,
    allowed_roles: Iterable[str] | None = None,
) -> list[Row]:
    """The memories this one replaced, newest first, following `updates` edges.

    A state change keeps its past: "moved to Lisbon" updates "lives in Porto",
    and a question about where someone lived before needs the older fact with
    the dates it held -- which a revision list of corrections cannot answer.
    Only superseded claims are history: one somebody since deleted stays
    deleted. `allowed_roles` is the search's trust policy; None admits all.
    """
    roles = sorted(allowed_roles) if allowed_roles is not None else None
    rows = conn.execute(
        """WITH RECURSIVE chain(id, depth) AS (
               SELECT r.to_id, 1 FROM memory_relations r
                WHERE r.from_id = %s AND r.relation = 'updates'
               UNION
               SELECT r.to_id, c.depth + 1 FROM memory_relations r
                 JOIN chain c ON r.from_id = c.id
                WHERE r.relation = 'updates' AND c.depth < %s
           )
           SELECT m.*, c.depth FROM chain c JOIN memories m ON m.id = c.id
            WHERE m.scope_id = ANY(%s) AND m.status = 'superseded'
              AND (%s::text[] IS NULL OR m.source_role = ANY(%s::text[]))
            ORDER BY c.depth, m.document_date DESC
            LIMIT %s""",
        (
            memory_id,
            limit,
            [uuid.UUID(str(s)) for s in scope_ids],
            roles,
            roles,
            limit,
        ),
    ).fetchall()
    return list(rows)


@maintenance.write_transaction
def supersede(
    conn: psycopg.Connection,
    *,
    old_id: str,
    new_id: str,
    scopes: Sequence[str],
    judge_run_id: int | None = None,
) -> Row:
    """Mark `old_id` as replaced by `new_id`, keeping it as dated history.

    The old claim was true until the new one was said, so its validity ends at
    the new memory's document date rather than at the write -- a backfilled
    window must not claim someone lived in Porto until the day it was imported.
    """
    new = conn.execute("SELECT document_date FROM memories WHERE id=%s", (new_id,)).fetchone()
    if new is None:
        raise KeyError(new_id)
    add_relation(conn, from_id=new_id, to_id=old_id, relation="updates", judge_run_id=judge_run_id)
    current = _load_for_write(conn, memory_id=old_id, scopes=scopes)
    ends = new["document_date"]
    if current["valid_until"] is not None and current["valid_until"] < ends:
        ends = current["valid_until"]
    return set_memory_status(
        conn,
        memory_id=old_id,
        scopes=scopes,
        status="superseded",
        superseded_by=new_id,
        valid_until=ends,
    )


@maintenance.write_transaction
def reinforce(conn: psycopg.Connection, *, memory_id: str, message_ids: Sequence[int]) -> bool:
    """Count another independent mention of an existing memory.

    One per new session among `message_ids`, so a fact repeated within one
    conversation is one mention and a preference restated a week later is two.
    Deliberately not a revision: nothing about the claim changed.
    """
    if not message_ids:
        return False
    fresh = conn.execute(
        """SELECT count(DISTINCT msg.session_id) AS n FROM messages msg
            WHERE msg.id = ANY(%s)
              AND msg.session_id NOT IN (
                  SELECT cited.session_id FROM memory_evidence e
                    JOIN messages cited ON cited.id = e.message_id
                   WHERE e.memory_id = %s AND NOT (e.message_id = ANY(%s)))""",
        (list(message_ids), memory_id, list(message_ids)),
    ).fetchone()
    added = int(fresh["n"]) if fresh else 0
    if added <= 0:
        return False
    conn.execute(
        "UPDATE memories SET source_count = source_count + %s WHERE id=%s",
        (added, memory_id),
    )
    return True


def recount_mentions(conn: psycopg.Connection, *, memory_id: str) -> int:
    """Set `source_count` from the distinct sessions a memory now cites.

    An assistant-sourced memory always counts once: the assistant saying the
    same thing again is not a second witness (decisions/0082).
    """
    row = conn.execute(
        """UPDATE memories m SET source_count = CASE WHEN m.source_role = 'assistant' THEN 1
               ELSE GREATEST(1, (
               SELECT count(DISTINCT msg.session_id) FROM memory_evidence e
                 JOIN messages msg ON msg.id = e.message_id WHERE e.memory_id = m.id)) END
            WHERE m.id = %s RETURNING source_count""",
        (memory_id,),
    ).fetchone()
    return int(row["source_count"]) if row else 0
