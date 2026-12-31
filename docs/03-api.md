# API

`openapi.json` is canonical and generates both SDKs. Requests and responses have named schemas; request models forbid extra fields, and strings, bounds, numbers, and enumerations are validated. Every handler resolves a `Principal` and takes its scopes from it — no endpoint reads an owner from configuration, and no request body may name one.

## Two authentication shapes

An **API key** (`X-API-Key: mk_<prefix>_<secret>`) is what an agent or hook sends. It is looked up by its clear-text prefix and compared in constant time against the stored sha256, identifies exactly one user, and needs no CSRF defence: nothing else can make the caller attach it. The secret is base64url and contains underscores of its own, so the token splits on exactly two separators.

A **session cookie** (`memkit_session`, HttpOnly, Secure, SameSite=Lax, sliding expiry) is what the dashboard uses. The browser attaches it to any request to this origin, including one a hostile page provokes, so a cookie-authenticated mutation must also carry `X-Requested-With: memkit`. A cross-origin form post or image load cannot set that header and CORS is closed, so its presence is the whole defence and no token round-trip is needed. Safe methods do not require it. When both credentials arrive, the key wins: an agent that sends a key means to act as that key's user.

`POST /v1/auth/login` counts failures per handle and per address and answers identically either way, so it cannot be used to discover which handles exist; five failures in a minute return `429`. Changing a password revokes every other session.

## Selecting a workspace

`X-Memkit-Workspace` names one workspace by slug or id, or `personal`. It narrows everything the request can reach to that workspace and makes it the destination of a write that names no scope. It can only select a workspace the caller is already in; any other value is `404`. Without the header a read covers every workspace the caller belongs to and a write is personal. `GET /v1/auth/me` lists them under `workspaces`.

A scope or subject is a slug, an entity id, or `workspace/slug`. A slug that exists in several of the caller's workspaces is `409` until one is named, and so is the word `team` for someone in several organizations. A conversation stays in the workspace it began in, so continuing it with another one selected is `409`.

## Groups

- auth: login, logout, `GET /v1/auth/me` (principal, scopes, and which are writable; renews a browser's cookie), password change;
- devices (decisions/0091): `POST /v1/auth/device` and `/v1/auth/device/token` start and collect a login without a credential; `lookup`, `approve` and `deny` answer one by its short code; `GET` and `DELETE /v1/auth/sessions` list and end browser sessions, and `POST /v1/auth/sign-out-others` ends the rest. All but the first two need a browser session, never a key;
- users: list, create, patch (display name, role, disabled). Creating and patching are administrator-only, and the last enabled administrator cannot be disabled. Listing is not: shared memory is unusable if you cannot see who your colleagues are. It returns the people the caller shares an organization with; an administrator also sees every account. Email and key activity are shown only to the person and to an administrator;
- api-keys: list, create, revoke. Only the person a key belongs to can create it, from a browser session, because it opens everything they can reach; an administrator may revoke any. The secret is returned once;
- organizations: `POST /v1/organizations` (the creator owns it), `GET /v1/organizations/{slug or id}/members`, `PATCH` and `DELETE …/members/{user_id}`, and `GET`, `POST` and `DELETE …/invites`. Members see who else is in; only owners change roles, remove people or invite, and anyone may remove themselves. The last owner cannot leave or be demoted (`409`). Renaming is `PATCH /v1/entities/{id}`;
- invites (decisions/0090): `POST /v1/invites/preview` says what a link opens, `/accept` joins with the caller's account, and `/register` creates an account and joins. The secret travels only in the body, and an unusable link is `404`;
- entities: list, create, get, patch, archive, aliases, members, `POST /v1/entities/resolve` (a conversational name to an entity), and `GET /v1/entities/{slug}/profile` (what the caller's workspaces know *about* this entity, and what lives *in* its scope). An entity is created in the selected workspace. Only an owner of it or of its organization changes who can see it;
- evidence: `POST /v1/evidence/events`, `POST /v1/evidence/events:batch` (up to 100), session close;
- memory: create, patch, archive, restore, review, list, get, `GET /v1/memories/facets` (kinds and tags in use), sources, history, `POST /v1/memories/search`, `POST /v1/memories/forget` (by request or ids, dry run by default), retrieval runs, and scoped feedback;
- dreaming: `POST /v1/dream` queues a link-and-infer pass over one writable scope (decisions/0078); a dry run unless `dry_run` is false, and refused when no judge model is configured;
- review: `GET /v1/review` — pending memories, unresolved mentions, conflicts, failed jobs, and budget warnings in one queue, because they share one question;
- attention: `POST /v1/attention/{id}/resolve` — link an unresolved name to an entity (which also teaches the alias, so the same name resolves by itself next time) or dismiss it;
- profiles: `POST /v1/profiles/render`;
- policies: list, create (administrator);
- privacy: `POST /v1/export`, `POST /v1/users/{id}/erase` with `confirm="ERASE ALL DATA"`;
- jobs: list, get, cancel, plus reindex, consolidation, and re-extraction planning;
- operations: administrator health, metrics and backup listing; sessions and messages in scopes the caller can read; and the caller's own model runs. An administrator sees that other people's jobs and model calls ran and what they cost, never what they said.

## Behaviour the schema does not state

A scope named in a request that the caller does not hold is `403` when it is in an organization they belong to, or is a colleague's private scope. One that does not exist, or is in a workspace they are not in, is `404`. A memory about something outside its workspace is `422`. A memory fetched by id from an unreachable scope is `404`, never `403` — otherwise the API is an existence oracle for other people's facts. A memory the caller can read but not write is `403` on mutation, which is a different fact about a row they were allowed to see.

Memory patches require `expected_revision` and return `409` when the row has moved underneath them; `POST /v1/memories/{id}/review` accepts an optional one. Every write bumps the revision and appends an immutable revision row, so a correction found by searching can be applied from the search result — which is why search returns `revision`. Moving a memory between scopes requires `move_scope=true` and changing its context requires `move_context=true`: both change who can read a fact, so they are said out loud rather than inferred from a field appearing in a patch.

Evidence and memory writes report authoritative storage separately from indexing; `stored` is the promise, `indexed` is the state of a derived view. Evidence indexing is the worker's job rather than the request's, because draining inline made a hundred-event hook batch wait for a hundred embeddings.

A manual save into the caller's own scope with `source_role` of `user` or `manual` is stored `confirmed`; anything else is `pending`. An exact duplicate in the same scope, kind, and context returns the existing id with `deduplicated: true` rather than a twin.

Search responses carry component scores, dropped ids by reason, `policy_id`, token use, timings, and an optional `retrieval_id`. Each result names when it was said (`document_date`), when it happened (`event_dates`), how many sessions mentioned it (`source_count`), and its time contribution (`temporal`); the response's `temporal` says what time the query was understood to mean. `as_of` sets the question's date, `since`/`until` filter by it, and `include_history`, `include_related` and `source_context_chars` attach replaced values, linked memories and source passages under the same budget. `rewrite_query` searches rephrasings too and returns them in `rewrites`. `POST /v1/retrieval-runs/{id}/feedback` accepts labels only for a result that run actually returned. The legacy feedback path HMACs its raw query and immediately discards it.

Long operations return a durable `job_id` and are inspected or cancelled through `/v1/jobs/{id}`. `POST /v1/admin/reextract` plans a re-extraction and never rewrites the store.

`GET /healthz` reveals only `{"ok": true}`. `/readyz` is public for orchestration and reports database, index, and embedder separately. Everything under `/v1` requires a credential except signing in and out and previewing or registering with an invitation, which are rate limited by address; the request body limit is 2 MB.
