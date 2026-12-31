"""Execute durable jobs with one connection and one fenced lease per operation."""

from __future__ import annotations

import logging
from typing import Any

from . import (
    consolidate,
    dream,
    entities,
    extract,
    jobs,
    maintenance,
    privacy,
    reextract,
    reindex,
    store,
    telemetry,
)
from .config import get_settings
from .http import judge_configured

logger = logging.getLogger(__name__)
MAX_WINDOWS_PER_JOB = 25


def queue_extraction(conn, *, session_id, agent_id, force, pending=0, user_id=None):
    windows = min(MAX_WINDOWS_PER_JOB, max(1, -(-max(pending, 0) // extract.WINDOW_SIZE)))
    return jobs.create(
        conn,
        kind="extraction",
        input_data={
            "session_id": session_id,
            "agent_id": agent_id,
            "force": force,
            "max_windows": windows,
        },
        call_limit=windows,
        user_id=user_id,
    )


def run(application, job_id: str) -> None:
    """Claims and completions belong here; domain operations own their transactions."""
    with application.state.db.borrow() as conn:
        try:
            job = jobs.claim(conn, job_id)
        except RuntimeError:
            return  # Another worker claimed it after the queue peek.
        holder = str(job["holder"])
        try:
            with jobs.heartbeat(conn, job_id, holder=holder, pool=application.state.db) as lost:

                def guard():
                    if lost.is_set():
                        raise jobs.LeaseLost(f"job heartbeat failed: {job_id}")
                    jobs.require_current(conn, job_id, holder)

                def cancelled():
                    guard()
                    return jobs.cancel_requested(conn, job_id)

                data = dict(job["input"] or {})
                cleanup_started = bool(data.get("erasure"))
                if cancelled() and not cleanup_started:
                    jobs.finish(conn, job_id, holder=holder, status="cancelled")
                    return
                result = _execute(application, conn, job, guard, cancelled)
                status = (
                    "cancelled"
                    if job["kind"] == "extraction" and result.get("cancelled")
                    else "complete"
                )
                jobs.finish(conn, job_id, holder=holder, status=status, result=result)
        except jobs.LeaseLost:
            logger.warning("discarded stale job execution: %s", job_id)
        except reindex.ReindexCancelled:
            try:
                jobs.finish(conn, job_id, holder=holder, status="cancelled")
            except jobs.LeaseLost:
                logger.warning("cancellation belongs to obsolete job lease: %s", job_id)
        except maintenance.MaintenanceBusy as exc:
            _defer(conn, job_id, holder, str(exc))
        except privacy.ErasureCleanupPending as exc:
            _defer(conn, job_id, holder, str(exc))
        except Exception as exc:
            logger.exception("%s job %s failed", job["kind"], job_id)
            code = (
                "erase_refused"
                if job["kind"] == "erase" and isinstance(exc, ValueError)
                else f"{job['kind']}_failed"
            )
            try:
                jobs.finish(
                    conn, job_id, holder=holder, status="failed", error_code=code, error=str(exc)
                )
            except jobs.LeaseLost:
                logger.warning("failure belongs to obsolete job lease: %s", job_id)


def _queue_dreams(conn, *, job_id: str, user_id: str) -> list[str]:
    """One dream per scope this extraction wrote into, unless one is pending."""
    settings = get_settings()
    scopes = [
        str(row["scope_id"])
        for row in conn.execute(
            """SELECT DISTINCT m.scope_id FROM memories m
                 JOIN judge_runs r ON r.id = m.judge_run_id
                WHERE r.job_id = %s""",
            (job_id,),
        )
    ]
    queued = []
    for scope_id in scopes:
        job_id, created = dream.queue(
            conn, scope_id=scope_id, user_id=user_id, max_clusters=settings.dream_max_clusters
        )
        if created:
            queued.append(job_id)
    return queued


def _queue_session_dreams(conn, *, session_id: str, user_id: str) -> list[str]:
    """One dream per scope a closed session's memories live in (decisions/0085).

    A session ending is the clearest "gone quiet" there is, so dynamic dreaming
    does not wait for the idle timer once the last window is extracted.
    """
    settings = get_settings()
    scopes = [
        str(row["scope_id"])
        for row in conn.execute(
            """SELECT DISTINCT m.scope_id FROM memories m
                 JOIN memory_evidence e ON e.memory_id = m.id
                 JOIN messages msg ON msg.id = e.message_id
                WHERE msg.session_id = %s AND m.status = 'active'""",
            (session_id,),
        )
    ]
    queued = []
    for scope_id in scopes:
        dream_id, created = dream.queue(
            conn, scope_id=scope_id, user_id=user_id, max_clusters=settings.dream_max_clusters
        )
        if created:
            queued.append(dream_id)
    return queued


# One scheduled maintenance pass per day, however many processes tick.
MAINTENANCE_LOCK = "memkit:scheduled-maintenance"


def schedule_maintenance(conn) -> str | None:
    """Queue today's consolidation pass unless one was queued in the last day."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (MAINTENANCE_LOCK,))
        recent = conn.execute(
            """SELECT 1 FROM jobs WHERE kind='consolidation'
                 AND COALESCE((input->>'scheduled')::boolean, false)
                 AND created_at > now() - interval '24 hours' LIMIT 1"""
        ).fetchone()
        if recent:
            return None
        return jobs.create(
            conn,
            kind="consolidation",
            input_data={"scheduled": True, "dry_run": False, "merge": False},
            call_limit=0,
        )


def tick(application, conn) -> dict[str, Any]:
    """Periodic work no request asks for: dynamic dreams and daily maintenance.

    Called by the worker about once a minute. Both halves only queue jobs, so a
    slow dream or consolidation never holds up the loop that runs them.
    """
    settings = get_settings()
    dreams: list[str] = []
    if settings.dreaming == "dynamic" and judge_configured(settings):
        for due in dream.due_scopes(
            conn,
            idle_minutes=settings.dream_idle_minutes,
            batch=settings.dream_batch,
            min_interval_minutes=settings.dream_min_interval_minutes,
        ):
            dream_id, created = dream.queue(
                conn,
                scope_id=due.scope_id,
                user_id=due.user_id,
                max_clusters=settings.dream_max_clusters,
            )
            if created:
                dreams.append(dream_id)
    scheduled = schedule_maintenance(conn) if settings.maintenance == "daily" else None
    return {"dream_job_ids": dreams, "maintenance_job_id": scheduled}


def _defer(conn, job_id, holder, reason):
    try:
        jobs.defer(conn, job_id, holder=holder, error=reason)
    except jobs.LeaseLost:
        logger.warning("retry belongs to obsolete job lease: %s", job_id)


def _active_actor(conn, user_id):
    """Hold the actor's current role/enablement stable within this transaction."""
    row = conn.execute(
        "SELECT id,role FROM users WHERE id=%s AND disabled_at IS NULL FOR SHARE", (user_id,)
    ).fetchone()
    if row is None:
        raise PermissionError("job actor no longer exists or is disabled")
    return row


def _execute(application, conn, job, guard, cancelled) -> dict[str, Any]:
    settings = get_settings()
    state = application.state
    job_id = str(job["id"])
    data = dict(job["input"] or {})
    match job["kind"]:
        case "extraction":
            outcome = extract.run_session_extraction(
                conn,
                max_windows=int(data.get("max_windows") or 1),
                cancelled=cancelled,
                guard=guard,
                session_id=data["session_id"],
                agent_id=data["agent_id"],
                api_key=settings.anthropic_api_key,
                gemini_api_key=settings.gemini_api_key,
                project=settings.vertex_project,
                location=settings.vertex_location,
                monthly_limit_usd=settings.monthly_cost_limit_usd,
                model=settings.judge_model,
                job_id=job_id,
                force=bool(data.get("force")),
                client=state.qdrant,
                embedder=state.embedder,
                dedup_cosine=settings.dedup_cosine,
                semantic=getattr(state, "semantic", None),
                prompt_version=settings.prompt_version or None,
            )
            if outcome.error:
                raise RuntimeError(outcome.error)
            continuation = None
            with conn.transaction():
                guard()
                was_cancelled = jobs.cancel_requested(conn, job_id)
                remaining = extract.messages_since_last(conn, data["session_id"])
                if (
                    not was_cancelled
                    and outcome.claimed
                    and remaining >= (1 if data.get("force") else extract.WINDOW_SIZE)
                ):
                    continuation = queue_extraction(
                        conn,
                        session_id=data["session_id"],
                        agent_id=data["agent_id"],
                        force=bool(data.get("force")),
                        pending=remaining,
                        user_id=job["user_id"],
                    )
            dreams = (
                _queue_dreams(conn, job_id=job_id, user_id=str(job["user_id"]))
                if outcome.applied
                and job["user_id"]
                and settings.dreaming == "after_extraction"
                and judge_configured(settings)
                else []
            )
            if (
                settings.dreaming == "dynamic"
                and judge_configured(settings)
                and job["user_id"]
                and continuation is None
                and not was_cancelled
                and remaining == 0
                and conn.execute(
                    "SELECT 1 FROM sessions WHERE id=%s AND ended_at IS NOT NULL",
                    (data["session_id"],),
                ).fetchone()
            ):
                dreams = _queue_session_dreams(
                    conn, session_id=data["session_id"], user_id=str(job["user_id"])
                )
            state.worker.wake()
            return {
                **outcome.as_dict(),
                "continuation_job_id": continuation,
                "dream_job_ids": dreams,
                "cancelled": was_cancelled,
            }
        case "export":
            with conn.transaction():
                guard()
                actor = _active_actor(conn, job["user_id"])
                if str(actor["id"]) != data["user_id"]:
                    raise PermissionError("export target no longer matches its actor")
                current_scopes = {
                    str(row["id"]) for row in entities.visible_to(conn, str(actor["id"]))
                }
                saved_scopes = data.get("authored_scopes")
                authored_scopes = sorted(
                    current_scopes
                    if saved_scopes is None
                    else current_scopes.intersection(saved_scopes)
                )
            result = privacy.export_user(
                conn,
                user_id=data["user_id"],
                export_dir=settings.export_dir,
                private_scope_id=data["private_scope_id"],
                authored_scopes=authored_scopes,
            )
            return {**result, "path": str(result["path"])}
        case "erase":
            return privacy.erase_user(
                conn,
                state.qdrant,
                user_id=data["user_id"],
                private_scope_id=data["private_scope_id"],
                export_dir=settings.export_dir,
                backup_dir=settings.backup_dir,
                job_id=job_id,
                guard=guard,
            )
        case "reindex":
            return reindex.rebuild(
                conn,
                state.qdrant,
                state.embedder,
                cancelled=cancelled,
                guard=guard,
                index_roles=store.index_roles_for(settings.index_assistant_turns),
            )
        case "consolidation":
            # The daily pass (decisions/0085) has no actor: nobody asked for it,
            # it spends nothing, and it only expires, demotes and folds exact
            # duplicates -- no semantic grouping, no merge.
            scheduled = bool(data.get("scheduled"))

            def consolidation_guard():
                guard()
                if scheduled:
                    return
                actor = _active_actor(conn, job["user_id"])
                # The plan names memories in every scope it covers, so being an
                # administrator is no reason to be shown somebody else's.
                for scope_id in sorted(set(data["scope_ids"])):
                    store.require_scope_write(conn, user_id=str(actor["id"]), scope_id=scope_id)

            with conn.transaction():
                consolidation_guard()
            scope_ids = (
                [
                    str(row["id"])
                    for row in conn.execute("SELECT id FROM entities WHERE archived_at IS NULL")
                ]
                if scheduled
                else data["scope_ids"]
            )
            outcome = consolidate.run(
                conn,
                scope_ids=scope_ids,
                stale_days=settings.consolidate_stale_days,
                demotion=settings.consolidate_demotion,
                importance_floor=settings.consolidate_importance_floor,
                dry_run=bool(data.get("dry_run", True)),
                embedder=None if scheduled else state.embedder,
                client=None if scheduled else state.qdrant,
                consolidate_cosine=settings.consolidate_cosine,
                merge=bool(data.get("merge", False)) and not scheduled,
                merge_model=settings.judge_model,
                monthly_limit_usd=settings.monthly_cost_limit_usd,
                anthropic_api_key=settings.anthropic_api_key,
                gemini_api_key=settings.gemini_api_key,
                project=settings.vertex_project,
                location=settings.vertex_location,
                user_id=job["user_id"],
                guard=consolidation_guard,
            )
            if scheduled:
                # Startup used to be the only time retrieval telemetry was
                # pruned; an instance that never restarts kept it forever.
                with conn.transaction():
                    telemetry.prune(conn, retention_days=settings.telemetry_retention_days)
            state.worker.wake()
            return outcome.as_dict()
        case "dream":
            with conn.transaction():
                guard()
                actor = _active_actor(conn, job["user_id"])
            result = dream.run(
                conn,
                scope_id=data["scope_id"],
                user_id=str(actor["id"]),
                client=state.qdrant,
                embedder=state.embedder,
                model=settings.judge_model,
                monthly_limit_usd=settings.monthly_cost_limit_usd,
                api_key=settings.anthropic_api_key,
                gemini_api_key=settings.gemini_api_key,
                project=settings.vertex_project,
                location=settings.vertex_location,
                max_clusters=int(data.get("max_clusters") or settings.dream_max_clusters),
                dry_run=bool(data.get("dry_run", False)),
                job_id=job_id,
                guard=guard,
            )
            state.worker.wake()
            return result.as_dict()
        case "reextract_report":
            return reextract.dry_run_report(conn, scope_ids=data["scope_ids"])
        case _:
            raise ValueError(f"no handler for job kind {job['kind']!r}")
