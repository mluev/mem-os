# Setup and operations

Read this when Memkit is not connected yet, when the user asks to manage their
account, access or data, or when they ask you to operate a hosted server.
Everything here acts on real accounts and data, so run it only on request. Show
the user what a destructive command will do before running it.

## Get access

Who does what:

| Who | What they do |
|---|---|
| A new person | Opens the invitation link an owner sent them and chooses a handle and password |
| Anyone with an account | Runs `memos login` once on each machine and approves it in the browser |
| An agent | Uses the login of the machine it runs on; it has no account of its own |

### Install the CLI

It needs Python 3.11 or newer and [uv](https://docs.astral.sh/uv/):

```bash
uv tool install "git+https://github.com/mluev/mem-os@master#subdirectory=cli"
```

From a checkout use `uv tool install ./cli`, and from a release
`uv tool install memos_cli-*.whl`. `pipx install` works too.

To upgrade, run the same command with `--force`, then `memos agents install` so
that the agents get the new skill too. `invalid choice: 'login'` means that the
installed version is older than 0.2.0:

```bash
uv tool install --force "git+https://github.com/mluev/mem-os@master#subdirectory=cli"
```

### Log in

A person at their own terminal needs one command. It opens the browser and waits:

```bash
memos login
```

An agent does it in two steps, because the user must see the link in between:

```bash
memos login --start --json
memos login --finish --json
```

- `--start` returns `approve_url` and `user_code`. Give the user both, and ask
  them to approve only if the page shows the same code.
- `--finish` waits for the answer. `--wait SECONDS` returns sooner; run
  `--finish` again to go on. After ten minutes, start again.
- The link can be opened on any device, so this also works on a server that has
  no browser.
- It connects to `https://memos.nots.bot` unless told otherwise, so do not ask
  for an address. For another server add `--url https://its-address`, without
  `/ui`; it is saved with the connection.

Then connect the agents and check:

```bash
memos agents install --json
memos status --json
memos whoami --json
```

### What the login can do

- It reaches everything its person can: their personal memory and all their
  organizations. Each person logs in as themselves, never with a shared account,
  so that one can be removed without the others.
- The key is saved on this machine only. It stops working after 90 days without
  use. On an `authentication` error, log in again.
- To take access away, run `memos logout --json` on the machine, or revoke it on
  the dashboard's Devices page. Changing the password does not end it; "Sign out
  everywhere else" on that page does.

### Without approving in a browser

For automation, use a key made on the Devices page, or a password file:

```bash
memos setup --api-key-file ./memos-key --json
memos setup --handle alice --password-file ./password --agents claude codex --json
```

Never ask the user to paste secrets into the chat. Point them to a key or
password file, or to `-` for stdin in their own terminal.

### Invite a person

On the dashboard: choose the organization, then Members, then Invite. Or, when
the user asks for it, `memos organizations invites create acme --label "Sam" --json`.
The link works once, for seven days, for whoever holds it, so give it only to
the user. The new person will be able to read everything in that organization.

### Check the connection

`memos status` checks the URL, identity and service readiness together.
`memos health` and `memos ready` check the service without signing in.

Several servers or identities:

```bash
memos connections list --json
memos connections use work --json
memos connections remove old --json
memos search "on-call rota" --connection work --json
```

- The connection is chosen in this order:
  1. `--connection`
  2. `MEMOS_CONNECTION`
  3. the repository's `.memkit.toml` `connection`
  4. the saved default
- `--url` and `MEMOS_URL` override the URL.

## Workspaces

A person has a private personal workspace and belongs to any number of
organizations. Everyone in an organization can read everything in it.
`memos whoami --json` lists them.

```bash
memos search "launch date" --in acme --json
memos remember "Launch is in March" --in acme --json
memos search "gift ideas" --in personal --json
```

- Without `--in`, reads cover every workspace the user has and an unaddressed
  write is private.
- With `--in ORGANIZATION`, an unaddressed write is visible to everyone in that
  organization. Do that only when the user meant to share it.
- `MEMOS_WORKSPACE` or the repository's `.memkit.toml` `workspace` set it for
  every command.

```bash
memos organizations create --name "Acme" --json
memos organizations members list acme --json
memos organizations members update acme USER_ID --role viewer --json
memos organizations members remove acme USER_ID --json
memos organizations invites create acme --label "Sam" --json
memos organizations invites list acme --json
memos organizations invites revoke acme INVITE_ID --json
memos invites preview --data @invite.json --json
memos invites accept --data @invite.json --json
memos invites register --data @new-account.json --json
```

## Agent integrations

```bash
memos agents install --json
memos agents install claude hermes codex --json
memos agents install --skills-dir ~/.config/my-agent/skills --json
memos agents install codex --home ~/.codex-work --json
memos agents status --json
```

- The installer copies this skill (`mem-os/SKILL.md` and `references/`) into
  each agent's `skills` directory, or into any directory with `--skills-dir`.
- Claude also gets capture/recall hooks merged into `settings.json`.
- Hermes gets the Memkit memory provider.
- Existing configuration is preserved, and replaced files are backed up as
  `*.before-memos-*`. Re-running the installer upgrades in place.
- Codex and custom agents get the skill only, so use manual synchronization
  ([synchronization.md](synchronization.md)).
- The legacy server package installer, `memkit install-claude-code`, copies the
  same skill. Its hooks keep working on their own, but the skill needs `memos`
  installed and connected.

Repository defaults live in `.memkit.toml` at the repository root:

- `workspace`: the organization this repository belongs to, by slug. Captured
  conversations go there and recall searches only there. Without it they stay
  personal.
- `entity`: default shared scope for saves.
- `capture`: whether conversations here are uploaded.
- `recall`: whether adapters search on each prompt.
- `connection`: which saved connection to use.

## Accounts, keys and users

```bash
memos auth me --json
memos auth login --data @login.json --json
memos auth logout --json
memos auth password --data @password-change.json --json
memos keys list --json
memos keys create --name "ci-runner" --json
memos keys revoke KEY_ID --json
memos auth device start --name "build box" --json
memos auth device collect --data @device.json --json
memos auth device lookup --code BCDF-GHJK --json
memos auth device approve --code BCDF-GHJK --json
memos auth device deny --code BCDF-GHJK --json
memos auth browsers list --json
memos auth browsers end BROWSER_ID --json
memos auth browsers end-others --json
memos users list --json
memos users create --data @new-user.json --json
memos users update USER_ID --disabled --json
memos users erase USER_ID --confirm "ERASE ALL DATA" --json
```

- A new key's secret is shown once; tell the user where it went and never
  print it back unless asked.
- `auth login` and `auth logout` manage browser-style sessions; agents normally
  use the saved key instead. `memos login` is the command that signs a machine in.
- Making a key, approving a device and ending browser sessions need a signed-in
  browser. A key is refused, so that a leaked one cannot replace itself: send the
  user to the dashboard's Devices page.
- `users erase` irreversibly deletes a person's private data. Their authored
  shared memories remain the team's record. Run it only on an explicit request
  and confirm the target first.
- Users can erase themselves; administrators can erase anyone.

## Policies

```bash
memos policies list --kind retrieval --json
memos policies create --data @policy.json --json
```

Policies are versioned configurations for `extraction`, `retrieval`,
`retention` and `consolidation`, optionally per scope. Read
`memos schema policies create --json` before writing one.

## Export

```bash
memos export --output ./memkit-export.json --json
memos jobs download JOB_ID --output ./memkit-export.json --json
```

Export collects everything the user owns or authored. It runs as a job; with
`--output`, the CLI waits for the job and downloads the result.

## Diagnostics and administration

```bash
memos admin health --json
memos admin metrics --json
memos admin stats memories --days 30 --group-by kind --json
memos admin stats pipeline --days 7 --json
memos admin stats retrieval --days 7 --json
memos admin stats review --days 7 --json
memos admin stats users --days 30 --json
memos admin stats entities --limit 20 --json
memos admin judge-runs list --limit 20 --json
memos admin judge-runs get RUN_ID --json
memos admin backups --json
memos admin reindex --json
memos admin consolidate --dry-run --json
memos admin reextract --json
```

- Reindex, consolidation and re-extraction start background jobs. Follow them
  with `memos jobs get JOB_ID --wait 300 --json`.
- Admin commands need an administrator identity. A refusal is an answer, not
  something to work around.

## Hosted server (over SSH)

```bash
memos server install --host deploy@server --image ghcr.io/mluev/mem-os:memos-v0.1.0 --password-file ./admin-password --provider-key-file ./gemini-key
memos server status
memos server start
memos server doctor
memos server logs --limit 100
memos server restart
memos server upgrade --image ghcr.io/mluev/mem-os:memos-vNEXT
memos server tunnel
memos server reindex
memos server drain-index --limit 100
memos server consolidate --merge
memos server reextract-report
memos server eval --target memories --limit 50
memos server bench
memos server import-claude-code --path /srv/transcripts --user alice --apply
memos server import-sqlite --path /srv/old-memkit.db --user alice --pending
memos server stop
```

- Server commands orchestrate Docker Compose on the remote host through SSH;
  nothing runs in local Docker.
- Always use a versioned image, never `latest`.
- Imports read files on the server. `import-claude-code` previews unless
  `--apply` is given.

Backups:

```bash
memos server backup create --protected
memos server backup list
memos server backup verify ARTIFACT_ID
memos server backup download ARTIFACT_ID --output ./memory.dump
memos server backup prune
memos server backup restore ARTIFACT_ID --confirm RESTORE
```

Restore replaces all server data with the backup. Verify the backup first,
confirm with the user, and pass `--confirm RESTORE` only after they agree.

## Discovering everything else

```bash
memos commands --json
memos schema memories update --json
memos schema server backup restore --json
memos memories search --help
```

- `commands` lists every operation and local command.
- `schema` prints exact arguments, types and referenced definitions.
- Exit codes:
  - `2`: invalid input
  - `3`: authentication needed
  - `4`: forbidden
  - `5`: not found
  - `6`: revision conflict
  - `7`: service failure
  - `8`: timeout (inspect the job before retrying)
  - `9`: job failed
