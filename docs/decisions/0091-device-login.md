# 0091 — A machine is signed in by approving it in the browser

    Status:        accepted
    Date:          2026-12-31
    Supersedes:    —
    Superseded by: —
    Evidence:      tests/test_devices.py (including twelve collectors racing for one key), cli/tests/test_login.py
    Code:          src/memkit/devices.py, src/memkit/routers/devices.py, src/memkit/auth.py, cli/src/memos_cli/login.py, src/memkit/db.py (DDL_V6)
    Contract:      ../03-api.md#groups

## Decision

`memos login` asks the service to be let in and shows a link and a short code. Somebody signed in to the dashboard opens the link, compares the code, sees which machine is asking and from where, and approves it. The machine collects a key of its own and keeps it. Nobody types a password into a terminal an agent can read.

- The machine holds a 256-bit secret, and only that collects the key. The short code only lets a signed-in person say yes. Both are stored as SHA-256, live ten minutes, and are answered once.
- One `UPDATE` decides who collects, so several processes polling together get one key between them.
- Approving, making a key, and ending sessions need a browser session. A key is refused: one that leaked could otherwise make itself a successor and outlive being revoked.
- A key made this way reaches everything its person can and lapses after 90 days without use. Keys made by hand never lapse, as before.
- A browser session lasts 30 days from its last visit rather than 14 from signing in. `GET /v1/auth/me`, which the dashboard asks for on opening, renews the cookie too.
- The Devices page lists keys and browsers, and ends any one of them or all the others.

An agent cannot show output while a command is still running, so `memos login --start` prints the link and returns, and `--finish` collects.

## Alternatives and why not

**A handle and password in the terminal.** Still possible through `memos setup`, for machines without a browser. As the usual way in it puts the password where agents, shell history and screen recordings can see it.

**A redirect to a port on the machine**, as a desktop OAuth client does. It fails for a server reached over SSH, a container, or an agent in a sandbox, which are the machines that need this most.

**Short-lived tokens with refresh.** They limit how long a stolen one works, but the refresh token would sit in the same file. Revocation is checked on every request here, so ending one takes effect at once.

## Consequences

Two more routes accept a request without a credential: `POST /v1/auth/device` and `POST /v1/auth/device/token`. Starting is limited to five a minute for each address, and wrong codes to five a minute for each person.

Somebody can still be talked into approving a stranger's machine. The page shows the name and address, asks for the code to be compared, and says to refuse what they did not start. It never approves from the link alone.

Changing a password ends other browser sessions but not device keys. "Sign out everywhere else" ends both.
