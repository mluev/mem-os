# Retrieval

A search that names no `policy_id` uses `MEMKIT_DEFAULT_POLICY`, `neutral-v1` unless set: the fusion below (decisions/0084). `core-retrieval-v2` (decisions/0077) adds time, order, episode decay, mentions and inference, each described after it; `core-retrieval-v3` adds assistant info. Both are opt-in until the public benchmark (eval/bench) has measured them.

Policy `core-retrieval-neutral-v1` fuses three bounded candidate arms:

```text
relevance = 0.60 × dense + 0.30 × normalized_lexical + 0.10 × exact_entity
score     = relevance + 0.10 × importance + 0.05 × recency
```

The **dense** arm is Qdrant cosine over the `memories` collection, filtered on `scope_id` and `status`. The **lexical** arm is Postgres full text: caller terms are combined with `plainto_tsquery('russian', …)` — never interpreted as query syntax — and ranked by `ts_rank_cd` over the generated `search_tsv` column. This is BM25-style lexical ranking, and it replaces the FTS5 arm the weight was chosen for; `ts_rank_cd` is unbounded and higher-is-better, so scores are normalised by the best hit in the arm, which keeps it comparable with cosine without pushing an equally relevant second result below the abstention floor. Qdrant's collections still declare an unused `bm25` sparse slot (decisions/0050); nothing writes to it. The **exact-entity** arm matches literal substrings through the trigram index, because `ERR_X91Q` has no lexeme to stem, which is also what makes it independent of the lexical arm rather than a subset of it as it was under a shared FTS table.

Every arm carries the scope predicate: `scope_id = ANY(caller's scopes)` in SQL, a keyword filter in Qdrant. The dense filter is then re-applied when the candidate rows are fetched from Postgres, because the index is derived and can lag — a stale point must not leak a memory from a scope the caller has lost access to. A scope *named* in the request that the caller does not hold is a 403 before any arm runs; the predicate is for the default case of "everything I can read".

Before scoring, retrieval hard-filters inactive and expired rows, unrequested kinds and context, and assistant/agent provenance unless `include_untrusted` is set. Review status is not a filter: a pending memory is live and retrievable. Confidence is stored for audit but not used in ranking until an evaluation proves it is worth using.

The policy has an explicit minimum relevance (0.18 as seeded). Below it, search returns nothing, so an unrelated request stays silent rather than being answered with the least-distant fact. Token budgeting uses `tiktoken` with a conservative Unicode-aware fallback that counts words and punctuation independently rather than dividing by three.

An optional [semantic relevance block](experiments/jev.md) runs after the existing
filters and relevance floor, before the final limit and token budget. Shadow mode
observes without changing output, rerank changes ordering, and filter also removes
candidates below a configured usefulness score. Provider failure restores the
baseline. Scored items use the semantic 0–3 scale; unchecked tail items in pure
rerank mode retain their hybrid scores. Filter mode excludes the unchecked tail.
The block cannot recover a fact absent from the initial candidate set.

Generic filters support equality, membership, existence/absence, and logical `AND` over kind, agent, tags, and nested neutral context; `subject` narrows to facts about one entity. The returned explanation includes dense, lexical, entity and final scores, dropped IDs by reason, policy ID, token use, and per-arm timings. Each result also names its scope and subject, because a team instance returns facts from several scopes in one response and a caller that cannot tell them apart cannot say "the team decided" rather than "you decided".

`include_sources` attaches up to three verbatim evidence spans per returned memory, each re-sliced from the retained message and verified against its stored hash; a span that no longer matches is dropped, never returned altered. Ranking is unaffected — search runs over atomic facts, the spans carry the detail.

## Policy v2: time, mentions and inference

`core-retrieval-v2` keeps v1's weights and floor and adds, after the floor has been applied:

```text
score += 0.15 × window     1 if the memory's event (or saying) overlaps the query's time window
       + 0.05 × order      earliest/latest position among relevant candidates, when asked
       + 0.05 × mentions   min(1, log2(source_count) / 3)
       − 0.08 × guess      an inference nobody has confirmed
recency = 60-day half-life from the event for ordinary episodes (importance < 0.7)
```

The window comes from `temporal.parse_intent`, which recognises unambiguous English and Russian phrases ("yesterday", "last month", "в марте", "in May 2025", "3 weeks ago") relative to `as_of` — the question's date, defaulting to now — and says nothing otherwise. `since`/`until` are a hard filter on the same interval. `inference` is a trusted role under v2 and an untrusted one under v1.

Results carry `document_date`, `event_dates`, `source_count`, `is_static` and `temporal`. `include_history` attaches the values a result replaced with the date each stopped being true, `include_related` attaches `extends`/`derives` neighbours, and `source_context_chars` widens each cited excerpt to the passage around it on word boundaries; the excerpt itself is still verified against its hash. Neighbours re-check both ends against the caller's scopes and spend the same budget, history first.

`rewrite_query` searches up to three judge-written rephrasings with the same scopes, filters and policy and fuses all lists by reciprocal rank; failures fall back to the original. `MEMKIT_RERANK_MODEL` reorders the head of the list with a local cross-encoder blended with the fused score (decisions/0079); with rewrites it reorders the fused list once rather than each list.

## Policy v3: assistant info

`core-retrieval-v3` (alias `assistant-v3`) is v2 with `assistant` among the trusted roles and `− 0.05` for an assistant memory nobody has confirmed (decisions/0082). Under v1 and v2 assistant memories are dropped as untrusted, as before. With `MEMKIT_INDEX_ASSISTANT_TURNS=true` assistant turns are raw-indexed too, and `include_raw` returns them, labelled `source_role: assistant`, only to a policy that trusts the role. Profiles show assistant memories, like inferences, only once confirmed.

## Latency

Every search records per-stage timings — `embed_ms`, `dense_ms`, `lexical_ms`, `entity_ms`, `fetch_ms`, `scoring_ms`, `rerank_ms`, `rewrite_ms`, `context_ms` and `request_ms` end to end — and `/v1/admin/metrics` reports p50/p95 for each stage and per policy, over the caller's own runs (every run for an administrator). A rendered profile reports `timings.total_ms`.

## Forgetting

`POST /v1/memories/forget` finds candidates by request (hybrid search over the caller's writable scopes, bounded and thresholded, then verified by the judge by number when one is configured) or takes exact ids. It is a dry run unless asked otherwise; applying archives with a `forget_reason` (decisions/0080). A query whose matches the judge did not verify — none configured, or `verify=false` — is never applied: it returns 409, and the dry run's ids are what gets applied (decisions/0086).

## Profiles

The session preamble is a separate read path: no query, one bounded SQL statement per block, under the same expiry and trust rules. Five blocks, because they answer different questions and a single ranked list answers none of them well — **about** (identity, from the user's own scope), **style** (how they want an agent to work), **team** (rules everyone in the organization shares — the selected one, the project's own, or the only one the caller is in — excluding facts about a particular person, which belong on that person's page rather than in everyone's preamble), **project** (the workspace this session is in, when the caller's workspace resolves to an entity they can read), and **recent** (what has changed lately across every scope they can see). Each block gets a share of the token budget — 0.20/0.35/0.20/0.20/0.05 — and unspent budget rolls forward, so a user with no team rules gets a longer style block rather than a shorter profile.

Profile v3 orders durable blocks by `is_static`, importance and mention count, admits identity-level traits of any kind into **about**, keeps unconfirmed inferences out, and lets **recent** lead with upcoming events and then whatever was said or changed most lately.

Splitting them fixed a failure of the earlier stable/dynamic pair: the stable half was selected by `kind`, identity facts fell outside the configured kinds, and a user's name and role dropped out of context entirely once they were older than the dynamic window.

Retrieval feedback records independent usefulness and correctness signals against a run that actually returned the result.

## Optional contribution and source context

`MEMKIT_SEMANTIC_RETRIEVAL=contribution` uses a binary judgment of whether a
candidate supplies any requested detail. The older Score-based filter stays
available. See [the paired experiments](experiments/context-details.md) for the
observed partial-answer regression and the limitations of the new policy.

`MEMKIT_SEMANTIC_CONTEXT=select|compact` applies only to searches explicitly using
`include_raw=true`. It selects facts and user quotations together, returning facts
in `memories` and quotations in `raw`. Both spend `budget_tokens`; `used_tokens`
counts content plus six wrapper tokens per item, including supplemental
`include_sources` quotations. Quoted passages preserve message ID, exact character
offsets, scope and timestamp. A quotation is historical evidence, not a confirmed
current claim. All distributed semantic options remain off by default.

This path re-fetches raw hit IDs from Postgres before any model call, enforcing
current session scope, user role and request filters. The fact path retains its
existing trust/expiry rules. Explicit kind filters admit passages only when they
include `evidence`; subject filters cannot match unattributed raw passages.
Source excerpts attached by ordinary search also recheck the source session's
scope, which can differ from the scope of an extracted team fact.

Candidate arms are interleaved up to 60 items. Contribution is evaluated in
batches of 30 at a measured probability floor of 0.70. Optional compaction uses
at most 12 candidates and the same 0.70 floor for a separate redundancy judgment.
Only surviving earlier items may justify omitting a later one. Outages preserve
the input ordering; compaction failure preserves the relevance-ranked list.
See [decision 0073](decisions/0073-contribution-and-budgeted-source-context.md).

## Eligibility, revisions, and final packing

Scope, subject, kind, provenance, expiry, and compatible request predicates are applied before bounded lexical/identifier selection. Dense and raw candidates are reloaded from PostgreSQL and checked again; stale index entries never supply authoritative text. Dense refill is bounded to four batches, so pathological index drift or highly selective residual JSON filters can still underfill a result. Rebuild a drifting index instead of treating this as exhaustive search.

Exact deduplication and consolidation share conservative identity: scope, subject, kind, context, source role, and validity end must agree. Model-generated merges recheck the input revisions after inference and return generated wording to review. A concurrent correction is preserved.

New evidence links identify the revision they support. Current search citations never silently use a predecessor's wording. `/sources` separates `evidence` from `historical_evidence`; legacy spans carry `legacy_unversioned` and no invented revision assignment.

One final packer covers facts, raw passages, and source quotations in every mode, including provider failure. `limit` bounds facts plus raw passages; supplemental source quotations share the same text budget. `used_tokens` counts content tokens plus six wrapper tokens per item, not the full JSON response or arbitrary metadata. Oversized text is omitted rather than truncated through an exception or negation.
