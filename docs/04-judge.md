# Model extraction

The versioned extractor receives redacted evidence, same-context candidates, a numbered block of the entities the speaker can see, neutral context, and the window's recording date, which anchors relative time and `valid_until`. Each ADD/UPDATE must cite message ID and exact character range, or a verbatim `quote` from which the service derives the offsets. The service verifies membership, bounds, non-empty text, hashes the excerpt, derives source trust from the cited role, resolves routing, and only then writes. Rejected operations are counted and recorded with a per-op reason in the job result.

Assistant/agent-only evidence cannot add or update memory. DELETE is allowed because it cannot inject a claim. UPDATE/DELETE targets are constrained by scope and exact context.

Structured output is provider-enforced and then parsed again by `judge.Op`. Provider calls occur outside every write transaction, as do the embedding and index round-trips that plan write-time dedup: nothing slow may hold a write transaction open. Before a call, the job reserves a conservative maximum cost — the UTF-8 byte count of the prompt as an input floor, plus a full 4,096-token completion — and reconciles the actual cost afterwards. Spend plus active reservations cannot exceed the configured monthly ceiling.

One extraction job drains its session rather than a single window: it claims and processes windows in sequence, bounded by the job's call limit, and stops on the first window that makes no progress — nothing left to claim, a refusal by the gate, a provider error, or cancellation. Each window is one provider call, so the limit is both the spend bound and the work bound.

## Routing

The block covers the conversation's workspace and nothing else (decisions/0089). A personal conversation lists only the speaker and their own projects, so nothing said there can be filed into an organization. One held in an organization lists that organization, its projects and its members, and the only place outside it that a fact can go is the speaker's private scope.

A conversation held in an organization has more than one place a fact can go, and the model is the only participant that has just read the sentence, so it decides — but only by number, and only among entities it was shown. The prompt renders the block as `1. you, the speaker: …`, `2. team: …`, then projects, products, and teammates, each with the aliases people actually say. Operations return `scope` and `subject` as integers into that list. This is the same remap that stopped fabricated candidate ids (decisions/0054): a uuid shown to a model comes back subtly mutated, a name comes back guessed, while an integer outside the block is provably fabricated and is dropped as `unknown_entity`. The map is recorded with the run, so a stored fact can be explained later.

The rules, in the order they apply:

- A fact about the speaker needs no scope and no subject; when torn between the speaker and the team, the prompt says choose the speaker.
- A fact about a listed teammate sets `subject` and omits `scope`, and lands in the organization's own scope with that person as subject. In a personal conversation it stays personal, still naming them, and in a restricted project it stays with the project. Deliberately not private at work: the organization's picture of a person is shared, and the person can see and delete it (decisions/0063).
- A fact about a listed project, product, or company sets `scope` to its number; a rule stated for everyone sets `scope` to the team's number with no subject.
- A person who is *not* in the list resolves to nothing. The name is copied verbatim into `subject_name`, the fact stays in the speaker's private scope and unattributed, and a `needs_attention` item asks a human who was meant. Guessing which teammate was meant would put a claim on the wrong person's profile, which is worse than leaving it unattached.

Alias resolution is exact on the case-folded form. A named scope the speaker may not write to is refused rather than quietly redirected, because a fact written to the wrong scope is either a leak or a loss.

## Time, episodes and supersession (v11)

v11 keeps v10's routing, context and provenance rules and its exclusion of the assistant's work log, and stops discarding what people did and will do (decisions/0075). Something done, attended, bought, started, finished or planned at a time is `kind="episode"`; every episode carries `event_dates` — absolute, at the precision the user gave — and states its date in its text. A state with a natural end is kept with `valid_until` at that end. `is_static` marks identity-level traits. The service normalises dates, drops invalid ones rather than guessing, and stamps each write with `document_date`, the earliest cited message's time.

Every UPDATE names its `change`. `correction` rewrites the candidate in place, as every UPDATE did before. `supersede` writes the new claim as its own memory and marks the candidate `superseded`, true until the new one was said, linked by an `updates` edge (decisions/0076). An ADD may name the candidate it `extends`; a link to a candidate the model was never shown, or across scopes, is dropped and counted while the ADD stands. Candidates are rendered with when they were said. A near-duplicate ADD from a session the existing memory does not yet cite raises its `source_count`.

## Assistant info and the session before the window (v12)

v12 is v11 with two changes, opt-in with `MEMKIT_PROMPT_VERSION=v12`. The assistant's own words may support one kind of memory, assistant info: an answer, recommendation, list or plan it gave because the user asked, written as what the assistant said ("The assistant recommended Hotel Lisboa Plaza for the user's March trip"), citing the assistant's span (decisions/0082). Any cited assistant span labels the memory `assistant`, however much user text is cited beside it; such a memory cannot UPDATE or DELETE one a person stated (`assistant_cannot_revise_stated`), and a restatement of something already remembered links its evidence without counting another mention. The window shows 1,200 characters of each assistant turn instead of 220. The job result counts `assistant_sourced` writes and how many of them also cited user words (`assistant_mixed`).

The window is preceded by the last four messages before it, as EARLIER IN THIS SESSION, unnumbered; citing one is `evidence_invalid`, and `judge_runs.input.prior_message_ids` records which were shown (decisions/0083). A window of assistant turns alone is read when the question it answers is in that earlier context. v10 and v11 render and apply exactly as before.

## Dreaming

A second pass links and infers across memories written one window apart (decisions/0078). With `MEMKIT_DREAMING=after_extraction`, one dream is queued for each scope an extraction wrote into; with `dynamic` (decisions/0085), a tick in the worker queues one when a scope has been quiet for 15 minutes, 20 new stated memories have piled up, or a session has closed with its last window extracted, and not again within 30 minutes unless a full batch waits. a dream clusters the scope's recently changed memories with their nearest same-scope neighbours and asks, per cluster, for `updates`/`extends` links and at most two inferences, by number. Supersessions must run forward in time between stated claims with one subject and context. Inferences need two or more live stated premises and a 0.7 confidence floor, must not restate an existing memory, are written `source_role='inference'` and pending with a `derives` edge to each premise, and are never premises themselves; neither are assistant memories. A supersession applies at once and writes a `conflict` item to the actor's review queue, from which the old memory can be restored. A dream's result says whether the scope has `caught_up`. Every call reserves against the monthly ceiling and is logged with ids only.

## Rejection reasons

Recorded per operation in the job result, so a prompt regression is legible without a new table:

`evidence_invalid` (no citation, a message outside the window — including one shown only as earlier context — an ambiguous or non-verbatim quote, an out-of-range span), `assistant_only_source` (before v12), `assistant_cannot_revise_stated` (v12), `context_mismatch` (op context that cannot be mapped onto the session's own keys), `unknown_candidate`, `unknown_entity`, `scope_not_allowed`, `target_scope_mismatch`, `target_context_mismatch`. A vanished UPDATE/DELETE target counts as `skipped` rather than rejected; a near-verbatim ADD absorbed into an existing memory counts as `deduplicated`, and its citations are linked to that memory rather than lost.

Optional [semantic blocks](experiments/jev.md) run after exact evidence and routing
checks, outside the write transaction. Duplicate verification can veto a proposed
match; unavailable or uncertain judgments preserve a separate ADD. Targets must
match scope, subject, context, kind and validity and retain their planned revision
under a row lock. Support judgments remain advisory and appear as counts in the
job result; they never reject or quarantine a fact.

## The rate card

Prices are per million tokens, generated from `judge.MODELS`. An unknown model is
priced at the most expensive known rate, so an unrecognised identifier can never
under-report against the ceiling. A failure that proves no billing occurred
(missing key, refused connection, 4xx) records zero rather than the reserved
maximum; anything else is estimated for the prompt alone, since a completion
that never arrived was never charged.

<!-- generated:judge-rate-card -->
| model | $/Mtok in | $/Mtok out | |
|---|---|---|---|
| `gemini-3.5-flash-lite` | 0.30 | 2.50 |  |
| `gemini-3.1-flash-lite` | 0.30 | 2.50 | unverified |
| `gemini-3-flash-preview` | 0.30 | 2.50 | unverified |
| `gemini-3.5-flash` | 0.60 | 3.50 | unverified |
| `claude-haiku-4-5` | 1.00 | 5.00 |  |
| `claude-sonnet-5` | 2.00 | 10.00 |  |
| `claude-opus-5` | 5.00 | 25.00 |  |
<!-- /generated:judge-rate-card -->

## The registry

The prompt registry is in `prompts.py`; new rows carry its version. v9 is v8 plus the entity block and the routing rules above; v10 reorders them after the context rule; v11 adds episodes, event dates and the supersede/extends graph; v12 adds assistant info and the earlier-in-session block. v10 stays the default until v11 and v12 are measured; `MEMKIT_PROMPT_VERSION` names another version (an unknown name fails at startup), so switching needs no deploy. The dream (`d1`), query-rewrite (`q1`) and forget (`f1`) prompts live in the same registry. Provider failures, empty Anthropic tool output, tokens, latency, and cost are preserved in `judge_runs`. Secrets are scrubbed again immediately before provider egress.
