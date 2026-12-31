# Upgrade, backup, and recovery

These procedures target one self-hosted instance, which may hold several organizations. PostgreSQL is authoritative; Qdrant can be rebuilt. Keep the database, backup volume, and erasure receipts on durable storage, with a separately retained copy of the latest backup directory. A volume survives container replacement; it does not protect against losing the host.

## Upgrade from schema v1

1. Keep the existing application artifact and record its image digest. Stop traffic and all application/worker instances; leave PostgreSQL and Qdrant available.
2. Copy the old configured backup and export directories before replacing the container. Compose now mounts `/backups` and `/exports`; files previously stored under the container's home directory will not move automatically. Verify file hashes and ownership by application UID 10001.
3. Audit prior accepted erasures. With the new binary, initialize the external receipt baseline explicitly: `memkit backup init-erasure-manifest --confirm BASELINE --receipts receipts.json`. Each receipt supplies `user_id` and `private_scope_id` (UUIDs), optionally `accepted_at`. Omit `--receipts` only after establishing that no previous erasure needs replay. An existing backup history without its manifest fails closed.
4. Create a protected pre-migration archive with `memkit backup create --kind pre-migration --protected`. Backup creation does not upgrade the source schema. Copy the entire backup directory, including `erasures`, to independent durable storage.
5. Run `memkit backup restore-drill <archive>` with database-creation privileges. This restores into an isolated database, upgrades it, replays erasure receipts, validates constraints, and removes the temporary database. The source database is unchanged.
6. Start the new application with traffic still withheld. Startup applies additive schema v2: job retry availability and revision/evidence links. Existing memories, revisions, and citations remain; legacy evidence is explicitly unversioned. Rebuild the index with `memkit reindex`, then check readiness, pending deliveries, and representative capture/recall/correction flows before opening traffic.

Before deployment, retain a verified schema-v2-compatible application rollback artifact and its checksum. The [20 September build manifest](releases/2026-09-20-build.json) identifies the locally built, clean-install-tested wheel at `dist/readiness/schema-v2-rollback/memkit-0.3.0-py3-none-any.whl`, matching application source `f1e523d`, and its locked dependencies. These local binaries are not stored in Git; retain them in your release storage before deployment. A source checkpoint alone is not a deployable recovery artifact. A pre-v2 binary can reject the newer schema and is unsuitable for an application rollback. Never remove migration records or rewrite an applied migration to force an old binary to start. A database rollback is a separate offline recovery with erasure replay.

## Upgrade from schema v2 to v3

Schema v3 (decisions/0075–0078) is additive and applied on start like v2. It adds nullable time columns and backfills two of them in one statement each: `document_date` from each memory's earliest cited message, and `source_count` from the distinct sessions it cites. On a large store run the upgrade with traffic withheld and take a protected archive first, exactly as for v2. A schema-v2 binary refuses a v3 database, so retain a v3-compatible build for application rollback. After the upgrade, run `memkit reindex` so every Qdrant payload carries the new date fields; retrieval reads them from Postgres either way, so search is correct before the reindex finishes.

Defaults do not change: the extractor stays on prompt v10, search on `neutral-v1`, and dreaming is off. Each new behaviour is opt-in until the public benchmark has measured it: `MEMKIT_PROMPT_VERSION=v11` for episodes, event dates and supersession; `policy_id: core-retrieval-v2` per search; `MEMKIT_DREAMING=after_extraction` to queue dreaming after each extraction. Dreaming and query rewriting spend the same monthly ceiling as extraction.

## Upgrade from schema v3 to v4

Schema v4 (decisions/0089) lets one instance hold several organizations. It is applied on start like v3; take a protected archive first and keep a v4-compatible build, because an older binary refuses the new schema.

What the upgrade does to existing data:

- The team becomes the first organization, with the same members. Administrators become its owners.
- Its projects move into it. Projects everyone could see are now writable by every member who is not listed as a viewer. Projects restricted to their members stay restricted.
- Full transcripts of conversations already held in shared scopes stay with their author. Memories extracted from them are shared as before, and conversations started after the upgrade are open to the organization.

What changes for people:

- A new account belongs to no organization, and a new instance has none. Create one from the switcher in the dashboard and invite people from its Members screen, or use `memkit organizations create "Acme" --owner alice` and `memkit organizations member acme --user bob`. `MEMKIT_TEAM_NAME` is no longer read.
- A conversation is personal unless its scope or `X-Memkit-Workspace` says otherwise. A repository name no longer routes a conversation into an organization that was not selected.
- Administrators no longer read other people's transcripts, model runs or job results, and cannot create keys for them. They still manage accounts and revoke keys.
- `memkit erase` refuses to erase the only owner of an organization that has other members. Make somebody else an owner first.

`memkit doctor` reports organizations that have no owner, which replaying an erasure onto an older backup can leave behind; repair one with `memkit organizations member <slug> --user <handle> --role owner`.

`MEMKIT_WORKSPACE_MONTHLY_COST_LIMIT_USD` sets a ceiling for each workspace under the instance's own. It is 0, meaning none, until set.

## Upgrade from schema v4 to v5

Schema v5 (decisions/0090) adds one empty table for invitations and changes no existing row. It is applied on start. An older binary refuses the new schema, so take a protected archive first, as for v4.

## Upgrade from schema v5 to v6

Schema v6 (decisions/0091) adds an empty table for device logins and one nullable column on `api_keys`. It changes no existing row, and every existing key keeps working. Two behaviours change:

- `POST /v1/api-keys` needs a browser session. A script that used one key to make another gets `403`; use the dashboard's Devices page, `memos login`, or `memkit api-keys create` on the host.
- The Claude Code hook matches a repository by name among personal projects only. A repository whose conversations belong to an organization needs `workspace = "<slug>"` in its `.memkit.toml`. Without it they stay personal.

## Opt-in switches (October 2026)

All of these are off by default, passed through by `docker-compose.yml`, and reported by `GET /v1/admin/health` under `config`:

| setting | effect |
|---|---|
| `MEMKIT_PROMPT_VERSION=v12` | assistant info as evidence and the earlier-in-session block (decisions/0082, 0083) |
| `MEMKIT_DEFAULT_POLICY` | the policy a search uses when it names none; an unknown name refuses to start (decisions/0084) |
| `MEMKIT_INDEX_ASSISTANT_TURNS=true` | embed assistant turns as raw passages; roughly doubles raw-index work. Run `memkit reindex` after turning it on so earlier turns are indexed |
| `MEMKIT_DREAMING=dynamic` | dream a scope when it goes quiet, a batch piles up, or a session closes; `MEMKIT_DREAM_IDLE_MINUTES`, `MEMKIT_DREAM_BATCH`, `MEMKIT_DREAM_MIN_INTERVAL_MINUTES` tune it (decisions/0085) |
| `MEMKIT_MAINTENANCE=daily` | one consolidation pass a day with no actor: expiry, demotion, exact duplicates, telemetry pruning; never a semantic merge |
| `MEMKIT_RERANK_MODEL`, `MEMKIT_RERANK_REVISION` | the local cross-encoder; pin the revision |

## Network exposure

`docker-compose.yml` publishes the app on the host's loopback only (`127.0.0.1:8077`). Outside traffic goes through the TLS proxy, which reaches the app over the Compose network; clients that used `http://<host>:8077` directly must move to the HTTPS domain or an SSH tunnel.

`MEMKIT_TRUSTED_PROXIES` names the peers whose `X-Forwarded-For` and `X-Forwarded-Proto` are believed. It defaults to loopback, and the Docker image sets loopback plus the private ranges, because a container's proxy connects from a Docker network. Set it to the proxy's address if untrusted machines can reach the app over a private network. Trusting everyone is refused: the login limiter counts per client address.

## Automatic deployment on the single VM

A push to `master` reaches production by itself once its CI passes. `memos-deploy.timer` on the VM looks every two minutes; GitHub holds no key to the VM and no port is opened for it. For each new commit `deploy/gcp/memos-deploy.sh`:

1. waits until the `ci` and `memos-cli` runs of that push both succeed, and never deploys a commit where one failed;
2. builds the image while the old version keeps serving, then takes a backup;
3. starts the new version and waits until it is healthy, which is a short interruption;
4. otherwise returns to the previous version and does not try that commit again. If the new version had already upgraded the schema, the previous one refuses to start: fix forward or restore the backup.

It refuses a `master` that does not contain the running commit, because an older version cannot open a newer schema. Anybody who can push to `master` can therefore change production; protect that branch if more people get write access.

Install it once, from a checkout at `/opt/mem-os`:

```sh
sudo cp deploy/gcp/memos-deploy.service deploy/gcp/memos-deploy.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now memos-deploy.timer
```

`journalctl -u memos-deploy -n 50` shows what it did, `sudo systemctl start memos-deploy` looks at once, and `sudo systemctl disable --now memos-deploy.timer` stops it. A changed unit file has to be copied again, and a changed `Caddyfile` needs `docker compose restart caddy`.

## Routine operation

- Backups: `memkit backup create`, `list`, `verify <archive>`, and `prune`. Verification checks the checksum when supplied and fully decodes the archive; a successful isolated restore drill provides stronger evidence. Protected pre-migration backups are not pruned. Schedule backups and off-host copying through your existing operator tooling.
- Reindex: writes affecting indexed content pause with a retryable `503`; reads, job status, and cancellation remain available. Activation requires exact ID and payload validation. A failed or cancelled build leaves the previous live generation serving. Maintenance releases its database lock when its connection closes.
- Erasure: use the existing administrative command/API. Acceptance persists an external receipt before database deletion. Its administrative job remains visible after the account disappears. External cleanup retries until every managed vector generation and export is clean. Accepted erasure cannot be cancelled.
- Outages: PostgreSQL failure prevents authoritative writes. Qdrant failure allows storage but prevents search; queued index work resumes after recovery. Model providers are optional and never needed for direct capture or local retrieval. A provider failure does not erase evidence.

## Offline recovery

For CLI-managed installations, `memos server backup restore <id> --confirm RESTORE`
automates the offline sequence: protected recovery backup, restore into an empty
database, schema migration and latest erasure replay, database switch, removal of
managed vector generations and exports, reindex, and readiness verification.
The previous database is retained with connections disabled. Never enable it to
serve without applying current erasure receipts and rebuilding derived data.
A durable `restore_incomplete` marker blocks ordinary start/restart/upgrade after
failure; retry restore after resolving the reported failure. A process killed
during the database switch may require an operator to inspect database names and
connection gates first. Keep traffic stopped until cleanup and recovery finish.

1. Stop every application process and block external traffic. Preserve the **latest** external erasure manifest; do not replace it with an older copy from the backup date.
2. Verify the chosen archive, create a new empty PostgreSQL database, and set `MEMKIT_RESTORE_DATABASE_URL` to that replacement. Preserve the former database intact. Restore with matching PostgreSQL client tools:

   ```sh
   pg_restore --exit-on-error --no-owner --no-privileges \
     --dbname="$MEMKIT_RESTORE_DATABASE_URL" /backups/chosen.dump
   ```

3. Point `MEMKIT_DATABASE_URL` at the replacement database. Using the schema-v2-compatible binary and the retained backup volume, run `memkit backup replay-erasures` while offline. This upgrades a v1 archive before replaying receipts. A missing/invalid manifest or a shared-authorship conflict stops recovery. Investigate instead of reopening with resurrected data.
4. Remove the restored installation's old derived Qdrant collections/storage and managed exports. Scope removal to this installation. PostgreSQL and the external erasure manifest must remain intact. This also removes data from generations that are not currently live.
5. Run `memkit reindex` against an empty Qdrant instance. Start the application privately so detached erasure cleanup jobs can finish. Confirm `/readyz`, administrator job status, representative searches, and absence of erased users/data, then reopen traffic.

`memkit backup restore <artifact-id>` deliberately prints guidance instead of replacing a database under live connections. `restore-drill` never restores into the configured database and does not validate host disaster recovery, off-host backup completeness, or available production disk space.
