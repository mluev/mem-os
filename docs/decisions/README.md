# Decisions

One file per decision, immutable once accepted. Numbers are never reused.

A decision gets an entry here **only if a reader could reasonably ask "why not
the alternative?"** Factual corrections do not: when the Hermes documentation
said `input_schema` and the framework wanted `parameters`, that was simply wrong
and got fixed in the contract document, leaving no trace. Recording every
correction as a decision would bury the twenty that matter under fifty that
don't.

## Why a directory rather than one file

Code comments cite these by id. Before this log, roughly forty comments across
`src/` pointed at documents by path — and one pointed at a specific line number
in a file that has since changed by two hundred lines. A document path is a
maintenance surface; an accepted decision never moves, so `decisions/0031` stays
true forever.

## Format

```
Status:        accepted | declined | deferred | superseded
Date:          when it was decided
Supersedes:    an earlier id, or an archived document
Superseded by: filled in later, if ever
Evidence:      an anchor in ../measurements.md
Code:          where it lives
Contract:      the numbered document that states the outcome
```

Then **Decision** (one paragraph, imperative — what we do), **Alternatives and why
not** (the longer half when the status is `declined`), and for `deferred`, a
**Revisit when** with a stated trigger rather than "if it becomes a problem".

No entry restates a measured value; it links an anchor. `Status` and
`Superseded by` are the only fields ever edited after acceptance.

## The log

| id | decision | status |
|---|---|---|
| [0002](0002-four-genre-documentation.md) | Documentation splits into contract, measurement, decision, investigation | accepted |
| [0006](0006-source-role-and-may-write.md) | A fact may not derive solely from assistant turns, enforced at the write | accepted; superseded in part by 0082 |
| [0007](0007-no-events-journal.md) | No append-only `events` journal and no redaction endpoint | declined |
| [0008](0008-judge-model.md) | The judge is `gemini-3.5-flash-lite` on the Gemini Developer API | accepted |
| [0010](0010-minimal-thinking-level.md) | `thinking_level=MINIMAL`, because reasoning bills as output | accepted |
| [0011](0011-no-prompt-caching.md) | No prompt caching for the extractor | declined |
| [0012](0012-no-batch-api.md) | Batch API is used nowhere; `use_batch` returns 422 | superseded by 0052 |
| [0015](0015-no-language-rule.md) | The "write in the user's language" prompt rule is removed | declined |
| [0016](0016-one-home-for-prompt-text.md) | `judge.build_prompt()` is the only path to prompt text | accepted |
| [0018](0018-background-tasks-not-a-queue.md) | Extraction runs as a FastAPI background task; there is no queue | superseded by 0052 |
| [0019](0019-two-qdrant-collections.md) | Qdrant holds two collections, `memories` and `raw` | accepted |
| [0020](0020-reindex-loads-active-only.md) | Reindex loads `status='active'` only | accepted |
| [0025](0025-eager-embedder-load.md) | The embedder loads before the API accepts traffic | accepted |
| [0027](0027-importer-two-signals.md) | The transcript importer trusts two signals, not one | accepted |
| [0028](0028-no-similarity-floor.md) | No similarity floor on the read path | superseded by 0051 |
| [0029](0029-budget-tokens-not-elbow.md) | Output size is `budget_tokens`; no elbow cut, no request modes | declined |
| [0030](0030-dedup-stays-at-0.90.md) | Read-path dedup stays at 0.90 | accepted with doubt |
| [0031](0031-consolidate-at-0.92.md) | Consolidation clusters at cosine 0.92 | accepted |
| [0032](0032-cluster-connected-components.md) | Clusters are connected components, capped at six, partitioned by type | accepted |
| [0036](0036-content-based-eval-assertions.md) | Eval assertions are regexes over text, never memory ids | accepted |
| [0037](0037-answerable-by-partition.md) | Eval cases declare which targets can answer them | accepted |
| [0038](0038-stage-2-exit-gate.md) | Stage 2 was advanced on token density, not absolute MRR | accepted, with dissent |
| [0039](0039-relabel-v4-scoped-facts.md) | Legacy over-scoped facts are relabelled by a human | superseded by 0051 |
| [0040](0040-prefetch-timeout-and-warmup.md) | Prefetch gets 0.4 s and a background warm-up | accepted |
| [0042](0042-no-tool-results-by-default.md) | `send_tool_results` defaults to false | accepted |
| [0050](0050-bm25-deferred.md) | BM25 hybrid retrieval is deferred | superseded by 0051 |
| [0051](0051-memory-boundary-and-hybrid-retrieval.md) | Memory-only boundary, neutral context, hybrid retrieval and silence | accepted; lexical arm superseded by 0065 |
| [0052](0052-durable-jobs-and-outbox.md) | Durable jobs, outbox, reservations, and generation reindex | accepted; substrate superseded by 0059 |
| [0053](0053-prompt-v8-date-anchor-and-failure-modes.md) | Prompt v8: session-date anchor, named failure modes, rejection reasons | accepted |
| [0054](0054-semantic-candidates-with-integer-remap.md) | Semantic extraction candidates behind an integer id remap | accepted |
| [0055](0055-write-time-dedup-on-extraction-path.md) | Write-time dedup at 0.90 on the extraction path only | accepted |
| [0056](0056-semantic-consolidation-merge.md) | Semantic consolidation merge at 0.92, LLM-confirmed, flag-gated | accepted |
| [0058](0058-claude-code-skill-and-hooks.md) | Claude Code surface: one skill, three fail-open hooks, honest provenance | accepted |
| [0059](0059-postgres-truth-qdrant-index.md) | Postgres is the source of truth; Qdrant stays the derived index | accepted |
| [0060](0060-per-user-keys-and-sessions.md) | Per-user API keys and cookie sessions replace the single static key | accepted |
| [0061](0061-scope-is-authorization-subject-is-attribution.md) | Scope is the authorization boundary; subject is attribution | accepted |
| [0062](0062-application-scope-predicates-not-rls.md) | Scope predicates in the application with a fitness test, not RLS | accepted |
| [0063](0063-a-fact-about-a-teammate-is-a-team-fact.md) | A fact about a teammate goes straight into the team scope | accepted |
| [0064](0064-pending-is-a-column-and-stays-retrievable.md) | Automatic writes are pending, retrievable, and derived from a column | accepted |
| [0065](0065-postgres-russian-fulltext-replaces-fts5.md) | Postgres `russian` full text plus pg_trgm replaces FTS5 | accepted |
| [0066](0066-fresh-schema-v1-and-a-one-time-importer.md) | A fresh schema v1 with a one-time importer, not a ported ladder | accepted |
| [0067](0067-records-platform-removed-policies-stay.md) | The records platform is removed; policies stay | accepted |
| [0068](0068-replay-release-program-parked.md) | The replay/release/evaluation program is parked, keeping the planner | deferred |
| [0069](0069-docker-compose-on-coolify.md) | Docker Compose on Coolify; launchd dropped; a CPU embedding ladder | accepted |
| [0070](0070-numbered-entities-and-integer-routing.md) | Routing through a numbered ENTITIES block, behind the integer remap | accepted |
| [0071](0071-per-user-hooks-and-gated-recall.md) | Hooks carry a person's key, file into a scope, and may recall on request | accepted |
| [0072](0072-semantic-blocks-and-experiment-archives.md) | Independent semantic blocks and durable experiment archives | accepted |
| [0073](0073-contribution-and-budgeted-source-context.md) | Contribution and budgeted source context | accepted |
| [0074](0074-one-cli-only-agent-skill.md) | One agent-neutral, CLI-only Memkit skill for every agent | accepted |
| [0075](0075-episodes-and-two-dates.md) | Episodes are memories, and every memory has two dates | accepted |
| [0076](0076-supersede-extends-and-a-same-scope-graph.md) | Supersession keeps the past; links never cross a scope | accepted |
| [0077](0077-retrieval-policy-v2.md) | Retrieval policy v2: time, order, decay, mentions and inference | accepted |
| [0078](0078-dreaming-and-flagged-inferences.md) | Dreaming links and infers; inferences are flagged and never premises | accepted |
| [0079](0079-query-rewrites-and-cross-encoder.md) | Optional query rewrites fused by rank; optional local cross-encoder | accepted |
| [0080](0080-forget-matching.md) | Forget by request, verified, dry-run first, bound to ids | accepted |
| [0081](0081-public-benchmarks-and-memscore.md) | LoCoMo and LongMemEval with MemScore are the retrieval north star | accepted |
| [0082](0082-assistant-info-as-evidence.md) | Assistant info is evidence under prompt v12, and nothing else the assistant says | accepted |
| [0083](0083-session-context-across-windows.md) | The window is preceded by the session before it, never citable | accepted |
| [0084](0084-server-default-policy-and-policy-v3.md) | The server chooses the default retrieval policy; v3 trusts assistant info | accepted |
| [0085](0085-dynamic-dreaming-and-daily-maintenance.md) | Dream when a scope goes quiet; maintain once a day; list dream supersessions | accepted |
| [0086](0086-forget-by-ids-unless-verified.md) | Unverified forget matches are never applied; apply the dry run's ids | accepted |
| [0087](0087-private-spans-and-injected-context.md) | Private spans never leave; injected memory is never evidence | accepted |
| [0088](0088-benchmark-protocol-v2.md) | Benchmark protocol v2: own-scope search, reuse, stratified samples, paired tests | accepted |
| [0089](0089-workspaces-are-root-entities.md) | A workspace is a root entity, and nothing crosses between workspaces | accepted |
| [0090](0090-invitation-links.md) | An organization is joined by a single-use link its owner sends | accepted |
| [0091](0091-device-login.md) | A machine is signed in by approving it in the browser | accepted |
