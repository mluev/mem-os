# Memory and retrieval

Read this when you need more than the everyday commands in
[../SKILL.md](../SKILL.md): precise search, citations, profiles, metadata,
entities, history, review and feedback. Every command accepts `--json`,
`--help`, and `--data @file` for a full JSON body; `memos schema COMMAND --json`
prints the exact arguments.

## Search

`search` is `memories search` with the query as its first argument.

```bash
memos search "how do we deploy the api" --include-sources --json
memos search "release owner" --subject sasha --scopes '["mem-os"]' --json
memos search "database choices" --kinds '["decision","preference"]' --limit 5 --budget-tokens 800 --json
memos search "what did the user say about invoices" --include-raw --include-sources --json
```

- `--include-sources` attaches cited evidence to each result.
- `--include-raw` also returns original user passages that were never turned
  into facts. They are verbatim evidence, not confirmed facts.
- `--include-untrusted` adds assistant, agent and tool-sourced claims that are
  normally excluded. Label them as unconfirmed when you use them.
- `--scopes` narrows to named scopes. Naming a scope you cannot read is an error,
  not an empty result — report it.
- `--subject` narrows to facts about one person, project or other entity.
- `--filter` takes a JSON expression over `kind`, `agent_id`, `tags`, `subject_id`
  and nested `context` fields. It supports `eq`, `in`, `exists`, `absent` and
  `all` (logical AND), for example
  `{"all":[{"field":"tags","op":"in","value":["billing"]},{"field":"context.source_workspace","op":"eq","value":"api"}]}`.
  Put larger bodies in a file and pass `--data @search.json`.
- `--policy-id` applies a named retrieval policy. `--budget-tokens` caps the
  returned context.

### Time, history and source chunks

```bash
memos search "what did I do last month" --as-of 2026-09-29T12:00:00Z --json
memos search "trips" --since 2026-01-01T00:00:00Z --until 2026-06-30T23:59:59Z --json
memos search "where does Sasha work" --include-history --include-related --json
memos search "the half marathon" --include-sources --source-context-chars 600 --json
memos search "pkg mgr" --rewrite-query --json
```

- Every result has `document_date` (when it was said) and `event_dates` (when
  it happened, at the precision the speaker gave: `2026`, `2026-03` or
  `2026-03-14`). "Last month" in a query resolves against `--as-of`, which
  defaults to now. The response's `temporal` field says what time the query
  was understood to mean.
- `--since`/`--until` keep only memories whose event (or, without one, whose
  saying) falls in the window. A time phrase in the query only boosts, and
  only under `core-retrieval-v2` and `v3`.
- `--include-history` attaches the values a result replaced ("lived in Porto
  until 2026-04-02"); `--include-related` attaches memories that extend it or
  that it was inferred from. Both spend the same token budget.
- `--source-context-chars` returns the passage around each cited excerpt: the
  excerpt proves the claim, the passage carries the detail.
- `--rewrite-query` searches up to three rephrasings too and merges the
  rankings. It costs a model call; use it when a plain search came back thin.
- The default ranking is the server's (`neutral-v1` unless the operator set
  another). `--policy-id core-retrieval-v2` adds the time boost, first/latest
  ordering, mention counts and the inference penalty; the response's
  `temporal` field is only filled under it. `--policy-id assistant-v3` also
  returns what the assistant said earlier — results with `source_role:
  assistant` are the assistant's recommendations or answers, not facts the
  user stated; say so when you use one.

Each result includes its `scope`, `subject`, `kind`, `source_role`,
`review_status`, `revision` and score. The response carries a `retrieval_id`
and counts of what was dropped (by trust, validity, filter, relevance). Say
whether a fact is personal or shared: "the team decided" and "you decided" are
different claims.

Browse instead of searching with `memories list`. It pages with `--limit` and
`--offset`; `--all` fetches every page.

```bash
memos memories list --review-status pending --scope mem-os --json
memos memories list --tag billing --sort updated_at --order desc --limit 20 --json
memos memories facets --json
```

## Citations and evidence

```bash
memos memories get ID --json
memos memories sources ID --json
memos memories history ID --json
```

`sources` returns the original messages behind a memory, with excerpts, roles
and `evidence_status`:

- `current`: supports the current revision; cite it as support.
- `historical`: supported an earlier wording only; do not cite it for the
  current text.
- `legacy_unversioned`: revision support is unknown; say so.

Quote only the excerpt you rely on. If no evidence supports a claim, say it is
unsupported rather than repeating it as fact.

## Profiles

```bash
memos profile --json
memos profile --blocks '["about","style","project"]' --budget-tokens 800 --json
memos profile --workspace billing-service --dynamic-days 14 --json
memos profiles render --data @profile.json --json
```

The profile is a budgeted summary made of the `about`, `style`, `team`,
`project` and `recent` blocks. The workspace defaults to the current directory
name. Load it once per session, or again after context is lost. Use
`memos entities profile SLUG --json` for what is known about one entity.

## Writing with metadata

Use `memories create` when you need fields that `remember` leaves out. Its
required fields are `--text`, `--kind` and `--source-role`.

```bash
memos memories create --text "Invoices are generated on the 1st" --kind fact --source-role manual --tags '["billing"]' --importance 0.8 --json
memos memories create --text "Staging freeze until the audit closes" --kind decision --source-role manual --scope mem-os --valid-until 2026-10-31T00:00:00Z --json
memos memories create --data @memory.json --json
```

- `kind`: free text. Common values are `fact`, `preference`, `decision`,
  `instruction`, `person` and `project`.
- `source_role`:
  - `manual`: the user explicitly asked for the save.
  - `user`: something the user stated.
  - `agent` or `assistant`: your inference.
  - `tool`: tool output.
- Optional fields: `tags` (up to 20), `importance` and `confidence` (0–1),
  `valid_until` for facts that expire, `subject`, `scope`, and `context` for
  neutral structured metadata such as a workspace or ticket.
- `event_dates` records when something happened (`episode` is the kind for
  things people did or will do); `is_static` marks identity-level traits every
  profile should carry; `document_date` backfills when a claim was said.

```bash
memos memories create --text "Sasha ran the Lisbon half marathon on 2026-03-14" --kind episode --source-role manual --event-dates '["2026-03-14"]' --json
memos memories create --text "Sasha's native language is Russian" --kind fact --source-role manual --is-static --json
```

Memories are for durable knowledge and meaningful events, not transient task
state or secrets.

## Correcting, forgetting and restoring

```bash
memos memories update ID --text "Invoices are generated on the 2nd" --expected-revision N --json
memos memories update ID --subject sasha --expected-revision N --json
memos memories update ID --scope mem-os --move-scope --expected-revision N --json
memos memories archive ID --expected-revision N --json
memos memories restore ID --json
```

- Always read first, then pass the `revision` you read. A conflict means someone
  else changed the memory: read it again and reconcile.
- `--clear-subject` and `--clear-valid-until` remove those fields. Moving a
  memory to another scope requires `--move-scope`, plus `--move-context` to move
  its context too. The same scope rules apply as for new writes.
- `forget ID` and `memories archive ID` both archive reversibly.

### Forgetting by topic

```bash
memos memories forget-matching --query "everything about Project Titan" --json
memos memories forget-matching --ids '["ID1","ID2"]' --no-dry-run --reason "project cancelled" --json
```

It dry-runs by default and returns `candidates`; when a judge model is
configured it keeps only candidates really about the request (`verified`).
Show the user the candidates, then apply with exactly those `--ids`, so what is
forgotten is what they reviewed. Applying a `--query` directly works only when
the judge verified it; an unverified match is refused with 409 and must be
applied by ids. Only scopes you can write are touched.

### Dreaming: links and inferences

```bash
memos memories dream --scope mem-os --json
memos memories dream --scope mem-os --no-dry-run --json
```

A dream is a dry run unless `--no-dry-run` is given; it needs a judge model on
the server. Operators can also queue one after every extraction
(`MEMKIT_DREAMING=after_extraction`). It links a newer memory to one
it replaced or extends and may infer new claims from several memories.
Inferences have `source_role` `inference`, start pending review, and rank below
stated facts until confirmed — present them as inferences, never as something
the user said.

## Entities: people, projects, teams

```bash
memos entities list --kind project --json
memos entities resolve --name "Sasha" --json
memos entities get SLUG --json
memos entities profile SLUG --budget-tokens 600 --json
memos entities create --name "Billing service" --kind project --visibility members --json
memos entities update SLUG --description "Handles invoicing" --json
memos entities aliases add SLUG --alias "billing" --json
memos entities aliases remove SLUG ALIAS --json
memos entities members set SLUG USER_ID --role member --json
memos entities members remove SLUG USER_ID --json
memos entities archive SLUG --json
```

- An entity's slug is both a shared scope and a possible subject.
- Kinds are `project`, `product`, `company`, `person` and `custom`.
- Visibility is `members` or `team`.
- Member roles are `owner`, `member` and `viewer`.
- Resolve names before writing, so "Sasha", "sasha" and "Sasha K." land on the same
  subject. Add an alias when resolution fails for a known name.

Creating, archiving and changing membership changes who can read what, so only
do it when the user asks.

## Review and attention

```bash
memos review list --json
memos review list --kind memory --limit 20 --json
memos memories review ID --decision confirm --expected-revision N --json
memos attention resolve ITEM_ID --action link_entity --entity SLUG --json
memos attention resolve ITEM_ID --action dismiss --json
```

- Automatic, inferred and shared writes may wait in review. Pending memories
  are still retrievable, but say that they are pending.
- Review decisions are `confirm`, `decline` and `undo`.
- Only record a decision the user actually made; never confirm on their behalf.

## Retrieval feedback

```bash
memos retrieval list --limit 10 --json
memos retrieval feedback RETRIEVAL_ID --memory-id ID --useful --json
memos retrieval feedback RETRIEVAL_ID --memory-id ID --no-correct --json
memos retrieval legacy-feedback --memory-id ID --query "release owner" --useful --json
```

Send feedback when a recalled memory clearly helped or was wrong. It improves
ranking and flags stale facts. `retrieval legacy-feedback` exists only for older
clients that have no `retrieval_id`.
