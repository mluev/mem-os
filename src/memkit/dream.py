"""Dreaming: link and infer across memories that were written one window apart.

Extraction sees ten messages at a time. It can supersede a candidate it was
shown, but a claim from last month that a new window contradicts is often not
among its candidates, and what several memories imply together is invisible to
any single window. Dreaming is the second pass (decisions/0078):

1. Pick the memories in one scope that changed after the last one a dream
   fully processed (its watermark), oldest first.
2. Around each, gather its nearest neighbours in the same scope.
3. Ask the model, per cluster, for `updates`/`extends` links and at most two
   inferences, each naming the memories it depends on by number.
4. Verify everything against the database before writing: numbers in range,
   both ends active and in the scope, an `updates` pointing forward in time
   between claims with the same subject and context, an inference with two or
   more live premises that is not already stated.

An inference is written with `source_role='inference'`, `review_status=
'pending'` and a `derives` edge to each premise. It ranks below stated facts
until someone confirms it, and it is never a premise for another inference, so
guesses cannot compound.

Scopes never mix: every cluster lives in one scope, so nothing private can be
inferred into a shared space.
"""

from __future__ import annotations

import logging
import math
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import entities, judge, maintenance, prompts, provenance, store, vectors
from .db import Row, iso

logger = logging.getLogger(__name__)

# Memories a dream starts from, newest first. Each becomes at most one cluster.
MAX_FRESH = 40
# Neighbours gathered per fresh memory, and the similarity they need.
NEIGHBOURS = 6
NEIGHBOUR_FLOOR = 0.55
# An inference below this confidence is not written at all.
MIN_INFERENCE_CONFIDENCE = 0.7
# An inference at least this similar to an existing memory is already stated.
DUPLICATE_COSINE = 0.9
PREMISE_ROLES = ("user", "manual", "tool")


@dataclass
class DreamOutcome:
    fresh: int = 0
    clusters: int = 0
    calls: int = 0
    extended: int = 0
    superseded: int = 0
    inferred: int = 0
    cost_usd: float = 0.0
    skipped: list[dict[str, Any]] = field(default_factory=list)
    planned: list[list[str]] = field(default_factory=list)
    # The last fresh memory every cluster up to it was processed for, as
    # {"at", "id"}; the next automatic dream starts after it. None when this
    # run must not move it: a dry run, or nothing processed.
    watermark: dict[str, str] | None = None
    # Every fresh memory was processed and none were left beyond the cap: the
    # scope's dreamt state has caught up with what it knows (decisions/0085).
    # The benchmark waits on this the way Supermemory's waits on dreamingStatus.
    caught_up: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "fresh": self.fresh,
            "clusters": self.clusters,
            "calls": self.calls,
            "extended": self.extended,
            "superseded": self.superseded,
            "inferred": self.inferred,
            "cost_usd": round(self.cost_usd, 6),
            "skipped": self.skipped,
            "planned": self.planned,
            "watermark": self.watermark,
            "caught_up": self.caught_up,
        }


Watermark = tuple[datetime, str]


def last_dreamed(conn: psycopg.Connection, scope_id: str) -> Watermark | None:
    """Where the scope's next automatic dream starts, or None to start over.

    Read from completed dream jobs' watermarks, never from when they ran: a dry
    run, a run stopped by the budget, or one that reached `max_clusters` before
    its last fresh memory would otherwise mark memories it never looked at as
    dreamed, and nothing would look at them again.
    """
    row = conn.execute(
        """SELECT (result->'watermark'->>'at')::timestamptz AS at,
                  result->'watermark'->>'id' AS id
             FROM jobs
            WHERE kind='dream' AND status='complete' AND input->>'scope_id' = %s
              AND jsonb_typeof(result->'watermark') = 'object'
            ORDER BY 1 DESC, 2 DESC LIMIT 1""",
        (scope_id,),
    ).fetchone()
    return (row["at"], str(row["id"])) if row else None


def fresh_memories(
    conn: psycopg.Connection,
    scope_id: str,
    *,
    since: Watermark | datetime | None,
    limit: int = MAX_FRESH,
) -> list[Row]:
    """Memories changed after `since`, oldest first, so a capped run resumes.

    One extraction writes several memories in one transaction with the same
    `updated_at`, so the position is the (updated_at, id) pair, not the time.
    """
    if isinstance(since, datetime):
        after: tuple[datetime | None, uuid.UUID | None] = (since, None)
    elif since is None:
        after = (None, None)
    else:
        after = (since[0], uuid.UUID(since[1]))
    return conn.execute(
        """SELECT * FROM memories
            WHERE scope_id=%s AND status='active' AND source_role = ANY(%s)
              AND (valid_until IS NULL OR valid_until > now())
              AND (%s::timestamptz IS NULL
                   OR updated_at > %s::timestamptz
                   OR (updated_at = %s::timestamptz AND %s::uuid IS NOT NULL AND id > %s::uuid))
            ORDER BY updated_at, id LIMIT %s""",
        (scope_id, list(PREMISE_ROLES), after[0], after[0], after[0], after[1], after[1], limit),
    ).fetchall()


@dataclass
class Plan:
    # (index in `fresh` of the memory the cluster grew from, its members)
    clusters: list[tuple[int, list[Row]]]
    # How many fresh memories were looked at before `max_clusters` stopped it.
    considered: int


def plan_clusters(
    conn: psycopg.Connection,
    client: Any,
    embedder: Any,
    *,
    scope_id: str,
    fresh: Sequence[Row],
    max_clusters: int,
) -> Plan:
    """Each fresh memory with its nearest same-scope neighbours.

    A cluster whose members are all inside one already chosen is dropped, so a
    burst of related writes costs one call rather than one per write.
    """
    if not fresh:
        return Plan([], 0)
    vectors_by_id = dict(
        zip(
            [str(row["id"]) for row in fresh],
            embedder.encode([str(row["text"]) for row in fresh]),
            strict=True,
        )
    )
    chosen: list[tuple[int, list[Row]]] = []
    covered: list[set[str]] = []
    considered = 0
    for index, row in enumerate(fresh):
        if len(chosen) >= max_clusters:
            break
        considered = index + 1
        hits = vectors.search(
            client,
            vectors.MEMORIES,
            vectors_by_id[str(row["id"])],
            limit=NEIGHBOURS + 1,
            must=[vectors.keyword("scope_id", scope_id), vectors.keyword("status", "active")],
        )
        ids = [
            str(hit.id)
            for hit in hits
            if float(hit.score) >= NEIGHBOUR_FLOOR and str(hit.id) != str(row["id"])
        ]
        members = [row]
        if ids:
            members += conn.execute(
                """SELECT * FROM memories
                    WHERE id = ANY(%s) AND scope_id=%s AND status='active'
                      AND source_role = ANY(%s)
                      AND (valid_until IS NULL OR valid_until > now())
                    ORDER BY document_date, id""",
                ([uuid.UUID(i) for i in ids], scope_id, list(PREMISE_ROLES)),
            ).fetchall()
        if len(members) < 2:
            continue
        keys = {str(member["id"]) for member in members}
        if any(keys <= existing for existing in covered):
            continue
        # Oldest first, so "said" dates read in order.
        members.sort(key=lambda member: (member["document_date"], str(member["id"])))
        chosen.append((index, members))
        covered.append(keys)
    return Plan(chosen, considered)


def run(
    conn: psycopg.Connection,
    *,
    scope_id: str,
    user_id: str,
    client: Any,
    embedder: Any,
    model: str,
    monthly_limit_usd: float,
    api_key: str = "",
    gemini_api_key: str = "",
    project: str = "",
    location: str = "",
    since: Watermark | datetime | str | None = "auto",
    max_clusters: int = 8,
    dry_run: bool = False,
    job_id: str | None = None,
    guard: Callable[[], None] | None = None,
) -> DreamOutcome:
    """Dream over one scope on behalf of `user_id`, who must be able to write it."""
    outcome = DreamOutcome()
    with conn.transaction():
        if guard is not None:
            guard()
        store.require_scope_write(conn, user_id=user_id, scope_id=scope_id)
    start = last_dreamed(conn, scope_id) if since == "auto" else since
    fresh = fresh_memories(conn, scope_id, since=start)  # type: ignore[arg-type]
    outcome.fresh = len(fresh)
    plan = plan_clusters(
        conn, client, embedder, scope_id=scope_id, fresh=fresh, max_clusters=max_clusters
    )
    outcome.clusters = len(plan.clusters)
    outcome.planned = [[str(member["id"]) for member in cluster] for _, cluster in plan.clusters]
    if dry_run:
        return outcome
    if not fresh:
        outcome.caught_up = True
        return outcome
    # Everything before the first cluster that failed is done; nothing after it
    # may be marked dreamed, or the next run would never retry it.
    done = plan.considered
    for seed, cluster in plan.clusters:
        if guard is not None:
            with conn.transaction():
                guard()
        shown = [
            {
                "kind": member["kind"],
                "text": member["text"],
                "said": (iso(member["document_date"]) or "")[:10] or None,
                "event_dates": list(member["event_dates"] or []),
            }
            for member in cluster
        ]
        result = judge.structured_call(
            conn,
            kind="dream",
            prompt_version=prompts.DREAM_VERSION,
            prompt=prompts.render_dream(shown),
            schema=prompts.dream_schema(),
            name="emit_dream",
            model=model,
            monthly_limit_usd=monthly_limit_usd,
            audit={
                "scope_id": scope_id,
                "memory_ids": [str(member["id"]) for member in cluster],
            },
            api_key=api_key,
            gemini_api_key=gemini_api_key,
            project=project,
            location=location,
            user_id=user_id,
            scope_id=scope_id,
            job_id=job_id,
            # The inferences are kept as memories with their premises; the raw
            # answer would keep teammates' memory text past their erasure.
            record_output=False,
        )
        outcome.calls += 1
        outcome.cost_usd += result.cost_usd
        if result.error or result.raw is None or result.judge_run_id is None:
            outcome.skipped.append({"reason": result.error or "empty_response"})
            done = min(done, seed)
            if result.error in {"monthly_cost_limit_reached", "job_call_limit_reached"}:
                break
            continue
        stated = _stated_elsewhere(conn, client, embedder, scope_id=scope_id, answer=result.raw)
        with conn.transaction():
            maintenance.require_write(conn)
            if guard is not None:
                guard()
            store.require_scope_write(conn, user_id=user_id, scope_id=scope_id)
            _apply(
                conn,
                outcome,
                cluster=cluster,
                answer=result.raw,
                scope_id=scope_id,
                user_id=user_id,
                run_id=result.judge_run_id,
                stated=stated,
            )
    if done:
        last = fresh[done - 1]
        # Full precision: iso() drops microseconds, and a watermark rounded down
        # would put the memories written in that second back in every dream.
        at = last["updated_at"]
        outcome.watermark = {
            "at": at.isoformat() if isinstance(at, datetime) else str(at),
            "id": str(last["id"]),
        }
    outcome.caught_up = done == len(fresh) and len(fresh) < MAX_FRESH
    return outcome


def _number(value: Any, size: int) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number - 1 if 1 <= number <= size else None


def _lock_live(conn: psycopg.Connection, cluster: Sequence[Row], scope_id: str) -> dict[str, Row]:
    """Lock the cluster's still-live members, in id order, in one statement.

    One ordered lock instead of one row at a time in the model's order, so two
    writers touching overlapping memories cannot wait on each other.
    """
    rows = conn.execute(
        """SELECT * FROM memories WHERE id = ANY(%s) AND scope_id=%s AND status='active'
             AND (valid_until IS NULL OR valid_until > now())
            ORDER BY id FOR UPDATE""",
        ([uuid.UUID(str(member["id"])) for member in cluster], scope_id),
    ).fetchall()
    return {str(row["id"]): row for row in rows}


def _inference_texts(answer: dict[str, Any]) -> list[str]:
    return [
        str(item.get("text") or "").strip()
        for item in answer.get("inferences") or []
        if isinstance(item, dict)
    ]


def _stated_elsewhere(
    conn: psycopg.Connection, client: Any, embedder: Any, *, scope_id: str, answer: dict[str, Any]
) -> set[str]:
    """The proposed inferences that an existing memory already says.

    Embedding and the index lookup happen here, before `_apply` takes its row
    locks, so no lock is held across a model or network call.
    """
    return {
        text
        for text in _inference_texts(answer)
        if text and _already_stated(conn, client, embedder, scope_id=scope_id, text=text)
    }


def _apply(
    conn: psycopg.Connection,
    outcome: DreamOutcome,
    *,
    cluster: list[Row],
    answer: dict[str, Any],
    scope_id: str,
    user_id: str,
    run_id: int,
    stated: set[str],
) -> None:
    size = len(cluster)
    live_by_id = _lock_live(conn, cluster, scope_id)

    def live(index: int) -> Row | None:
        return live_by_id.get(str(cluster[index]["id"]))

    for link in answer.get("links") or []:
        if not isinstance(link, dict):
            continue
        source, target = _number(link.get("from"), size), _number(link.get("to"), size)
        relation = link.get("relation")
        if source is None or target is None or source == target:
            outcome.skipped.append({"reason": "invalid_link"})
            continue
        new, old = live(source), live(target)
        if new is None or old is None:
            outcome.skipped.append({"reason": "link_target_changed"})
            continue
        if relation == "extends":
            if store.add_relation(
                conn,
                from_id=str(new["id"]),
                to_id=str(old["id"]),
                relation="extends",
                judge_run_id=run_id,
            ):
                outcome.extended += 1
            continue
        if relation != "updates":
            outcome.skipped.append({"reason": "invalid_link"})
            continue
        # A replacement must come after what it replaces, be about the same
        # subject in the same context, and be a claim someone stated.
        if (
            new["document_date"] < old["document_date"]
            or new["subject_id"] != old["subject_id"]
            or dict(new["context"] or {}) != dict(old["context"] or {})
            or new["source_role"] not in PREMISE_ROLES
        ):
            outcome.skipped.append({"reason": "update_not_forward"})
            continue
        store.supersede(
            conn,
            old_id=str(old["id"]),
            new_id=str(new["id"]),
            scopes=[scope_id],
            judge_run_id=run_id,
        )
        # A model decided that one stated claim replaced another, across
        # sessions nobody reviewed together. It applies at once, as Supermemory
        # resolves updates, but a person sees it in the review queue and can
        # restore the old claim (decisions/0085).
        conn.execute(
            """INSERT INTO needs_attention (id,user_id,scope_id,kind,ref_memory_id,payload)
               VALUES (%s,%s,%s,'conflict',%s,%s)""",
            (
                str(uuid.uuid4()),
                user_id,
                scope_id,
                str(old["id"]),
                Jsonb(
                    {
                        "source": "dream",
                        "replaced_by": str(new["id"]),
                        "replacement": str(new["text"]),
                        "judge_run_id": run_id,
                    }
                ),
            ),
        )
        # No longer live: neither a later link nor an inference may use it.
        live_by_id.pop(str(old["id"]), None)
        outcome.superseded += 1

    written = 0
    for item in answer.get("inferences") or []:
        if written >= 2:
            break
        if not isinstance(item, dict):
            outcome.skipped.append({"reason": "invalid_inference"})
            continue
        text = str(item.get("text") or "").strip()
        try:
            confidence = float(item.get("confidence"))
        except (TypeError, ValueError):
            confidence = 0.0
        if not math.isfinite(confidence):
            confidence = 0.0
        numbers = sorted(
            {n for n in (_number(p, size) for p in item.get("premises") or []) if n is not None}
        )
        if not text or len(text) > 200 or len(numbers) < 2:
            outcome.skipped.append({"reason": "invalid_inference"})
            continue
        if confidence < MIN_INFERENCE_CONFIDENCE:
            outcome.skipped.append({"reason": "low_confidence"})
            continue
        premises = [live(n) for n in numbers]
        if any(premise is None for premise in premises):
            outcome.skipped.append({"reason": "premise_changed"})
            continue
        rows = [premise for premise in premises if premise is not None]
        # The index check ran before the lock; the hash check is repeated here
        # because an inference written by the previous cluster counts too.
        if text in stated or _hash_stated(conn, scope_id=scope_id, text=text):
            outcome.skipped.append({"reason": "already_stated"})
            continue
        subjects = {premise["subject_id"] for premise in rows}
        contexts = {repr(sorted(dict(premise["context"] or {}).items())) for premise in rows}
        memory_id = store.add_memory(
            conn,
            scope_id=scope_id,
            subject_id=str(next(iter(subjects)))
            if len(subjects) == 1 and None not in subjects
            else None,
            author_id=user_id,
            text=text,
            kind=(str(item.get("kind") or "fact").strip() or "fact")[:64],
            context=dict(rows[0]["context"] or {}) if len(contexts) == 1 else {},
            importance=min(0.6, max(float(premise["importance"]) for premise in rows)),
            confidence=min(1.0, max(0.0, confidence)),
            extraction_version=f"dream-{prompts.DREAM_VERSION}",
            judge_run_id=run_id,
            source_role=provenance.INFERENCE,
            review_status="pending",
            document_date=max(premise["document_date"] for premise in rows),
        )
        for premise in rows:
            store.add_relation(
                conn,
                from_id=memory_id,
                to_id=str(premise["id"]),
                relation="derives",
                judge_run_id=run_id,
            )
        written += 1
        outcome.inferred += 1


def _hash_stated(conn: psycopg.Connection, *, scope_id: str, text: str) -> bool:
    return bool(
        conn.execute(
            """SELECT 1 FROM memories WHERE scope_id=%s AND status='active' AND content_hash=%s
                LIMIT 1""",
            (scope_id, store.content_hash(text)),
        ).fetchone()
    )


def _already_stated(
    conn: psycopg.Connection, client: Any, embedder: Any, *, scope_id: str, text: str
) -> bool:
    if _hash_stated(conn, scope_id=scope_id, text=text):
        return True
    hits = vectors.search(
        client,
        vectors.MEMORIES,
        embedder.encode_one(text),
        limit=1,
        must=[vectors.keyword("scope_id", scope_id), vectors.keyword("status", "active")],
    )
    return bool(hits) and float(hits[0].score) >= DUPLICATE_COSINE


@dataclass(frozen=True)
class Due:
    scope_id: str
    user_id: str
    fresh: int
    reason: str


def due_scopes(
    conn: psycopg.Connection,
    *,
    idle_minutes: int,
    batch: int,
    min_interval_minutes: int,
) -> list[Due]:
    """Scopes whose new memories are ready to dream over (decisions/0085).

    Dynamic dreaming, after Supermemory's: a scope dreams when it has gone
    quiet -- nothing new for `idle_minutes` -- or when `batch` new memories
    have piled up, never on a fixed timer and never per extraction, so one
    dream sees a coherent batch instead of each window's fragment. A scope that
    dreamt less than `min_interval_minutes` ago waits, unless a full batch is
    already waiting. "New" is what the watermark has not covered, so a capped
    or interrupted dream is resumed by the next tick.

    The actor is the author of the newest fresh memory: a dream acts for
    somebody who can write the scope, and that is the person whose words it
    is about to reread.
    """
    rows = conn.execute(
        """WITH marks AS (
               SELECT DISTINCT ON (input->>'scope_id')
                      input->>'scope_id' AS scope_id,
                      (result->'watermark'->>'at')::timestamptz AS at,
                      (result->'watermark'->>'id')::uuid AS id
                 FROM jobs
                WHERE kind='dream' AND status='complete'
                  AND jsonb_typeof(result->'watermark') = 'object'
                ORDER BY input->>'scope_id', 2 DESC, 3 DESC
           ), last_run AS (
               SELECT input->>'scope_id' AS scope_id, max(finished_at) AS finished_at
                 FROM jobs
                WHERE kind='dream' AND status='complete'
                  AND NOT COALESCE((input->>'dry_run')::boolean, false)
                GROUP BY 1
           )
           SELECT m.scope_id::text AS scope_id, count(*) AS fresh,
                  max(m.updated_at) AS newest,
                  (array_agg(m.author_id ORDER BY m.updated_at DESC, m.id DESC))[1] AS author_id,
                  max(l.finished_at) AS last_dreamt
             FROM memories m
             LEFT JOIN marks k ON k.scope_id = m.scope_id::text
             LEFT JOIN last_run l ON l.scope_id = m.scope_id::text
            WHERE m.status='active' AND m.source_role = ANY(%s)
              AND (m.valid_until IS NULL OR m.valid_until > now())
              AND (k.at IS NULL OR m.updated_at > k.at
                   OR (m.updated_at = k.at AND m.id > k.id))
            GROUP BY m.scope_id
            ORDER BY min(m.updated_at)""",
        (list(PREMISE_ROLES),),
    ).fetchall()
    now = conn.execute("SELECT now() AS now").fetchone()["now"]
    due: list[Due] = []
    for row in rows:
        fresh = int(row["fresh"])
        full = fresh >= batch
        quiet = (now - row["newest"]).total_seconds() >= idle_minutes * 60
        recent = row["last_dreamt"] is not None and (
            (now - row["last_dreamt"]).total_seconds() < min_interval_minutes * 60
        )
        if not (full or quiet) or (recent and not full):
            continue
        author = str(row["author_id"]) if row["author_id"] else None
        if author is None:
            continue
        enabled = conn.execute(
            "SELECT 1 FROM users WHERE id=%s AND disabled_at IS NULL", (author,)
        ).fetchone()
        # The job re-checks under lock; this only avoids queueing a dream that
        # would fail at once for an actor who has since lost the scope.
        if enabled is None or str(row["scope_id"]) not in entities.writable_by(conn, author):
            continue
        due.append(Due(str(row["scope_id"]), author, fresh, "batch" if full else "idle"))
    return due


def queue(
    conn: psycopg.Connection, *, scope_id: str, user_id: str, max_clusters: int
) -> tuple[str, bool]:
    """Queue a dream for a scope unless one is already waiting or running.

    Returns the job that will dream over the scope's new memories and whether
    this call created it. The check and the insert run under a per-scope
    advisory lock: two extractions finishing together would otherwise both see
    no pending dream and queue two, which then write the same inferences.
    """
    from . import jobs

    with conn.transaction():
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"dream:{scope_id}",)
        )
        pending = conn.execute(
            """SELECT id FROM jobs WHERE kind='dream' AND status IN ('queued','running')
                 AND input->>'scope_id' = %s AND NOT COALESCE((input->>'dry_run')::boolean, false)
                ORDER BY created_at LIMIT 1""",
            (scope_id,),
        ).fetchone()
        if pending:
            return str(pending["id"]), False
        job_id = jobs.create(
            conn,
            kind="dream",
            input_data={"scope_id": scope_id, "max_clusters": max_clusters, "dry_run": False},
            call_limit=max_clusters,
            user_id=user_id,
        )
        return job_id, True
