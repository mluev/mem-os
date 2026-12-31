"""Log this machine in once, by approving it in a browser.

The browser is where the person already is and where their password belongs, so
nothing secret is typed into a terminal an agent can read. What comes back is a
key for this machine only, kept in connections.json, and revocable on its own.

Two shapes. A person runs `memos login` and it waits. An agent cannot show
output while a command is still running, so it runs `--start`, passes the link
on, and collects with `--finish`.
"""

import contextlib
import json
import os
import socket
import sys
import time
import webbrowser
from datetime import UTC, datetime

from . import config
from .client import protocol_error
from .connection import open_connection
from .errors import ClientError

NOT_WAITED_OUT = {"timeout", "unavailable", "server_error", "rate_limited"}


def pending_path():
    return config.config_dir() / "pending-login.json"


def machine():
    return f"memos on {socket.gethostname()}"[:200]


def text(payload, name):
    value = payload.get(name)
    if not isinstance(value, str) or not value:
        raise protocol_error()
    return value


def begin(client, *, browser=True):
    """Ask to be let in and tell the person where to approve it."""
    asked = client.post("/v1/auth/device", {"name": machine()})
    path = text(asked, "approve_path")
    if not path.startswith("/") or path.startswith("//"):
        raise protocol_error()
    pending = {
        "url": client.url,
        "device_secret": text(asked, "device_secret"),
        "user_code": text(asked, "user_code"),
        "approve_url": client.url + path,
        "expires_at": text(asked, "expires_at"),
        "poll_seconds": min(30, max(1, int(asked.get("poll_seconds") or 3))),
    }
    print(
        f"To log in, open:\n\n  {pending['approve_url']}\n\n"
        f"and check that it shows the code {pending['user_code']}.",
        file=sys.stderr,
        flush=True,
    )
    if browser and not os.environ.get("SSH_CONNECTION"):
        # The link is already printed, so a machine without a browser is fine.
        with contextlib.suppress(webbrowser.Error, OSError):
            webbrowser.open(pending["approve_url"])
    return pending


def wait(client, pending, seconds=None):
    """Poll until somebody answers. Returns the approved login."""
    try:
        expires = datetime.fromisoformat(pending["expires_at"].replace("Z", "+00:00"))
        left = (expires - datetime.now(UTC)).total_seconds()
    except (ValueError, TypeError) as exc:
        raise protocol_error() from exc
    deadline = time.monotonic() + (left if seconds is None else min(left, seconds))
    while True:
        try:
            answer = client.post(
                "/v1/auth/device/token", {"device_secret": pending["device_secret"]}
            )
        except ClientError as exc:
            # A blip while the person is still reading must not cost them the login.
            if exc.code not in NOT_WAITED_OUT:
                raise
            answer = {"status": "pending"}
        status = answer.get("status")
        if status == "approved":
            return {name: text(answer, name) for name in ("token", "key_id")}
        if status == "denied":
            raise ClientError(
                "The login was refused in the browser.", code="forbidden", exit_code=4
            )
        if status != "pending":
            raise protocol_error()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ClientError(
                f"Nobody has approved the login yet. Open {pending['approve_url']}"
                " or start again with memos login.",
                code="timeout",
                exit_code=8,
            )
        time.sleep(min(pending["poll_seconds"], remaining))


def remember(name, url, key, key_id):
    data = config.load()
    existing = data["connections"].get(name, {})
    if existing.get("url") != url:
        existing = {}
    data["connections"][name] = {**existing, "url": url, "key": key, "key_id": key_id}
    data["default"] = data["default"] or name
    config.save(data)


def finish(client, pending, name, seconds=None):
    approved = wait(client, pending, seconds)
    client.key = approved["token"]
    client.http.headers["X-API-Key"] = approved["token"]
    # Kept before anything else can fail: the server hands it over only once.
    remember(name, client.url, approved["token"], approved["key_id"])
    return client.get("/v1/auth/me")


def public_client(options, url, saved, factory):
    connection = {**saved, "url": url, "key": None}
    if url != saved.get("url"):
        connection.pop("server", None)
    return open_connection(
        connection, timeout=options.timeout, authenticated=False, factory=factory
    )


def saved_pending():
    try:
        pending = json.loads(pending_path().read_text())
        if not all(
            isinstance(pending[key], str)
            for key in ("url", "device_secret", "approve_url", "expires_at", "connection")
        ):
            raise ValueError
        return pending
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ClientError("No login is waiting; run memos login --start.") from exc


def login(args, options, factory):
    if args.finish:
        pending = saved_pending()
        saved = config.load()["connections"].get(pending["connection"], {})
        client = public_client(options, pending["url"], saved, factory)
        try:
            try:
                identity = finish(client, pending, pending["connection"], args.wait)
            except ClientError as exc:
                if exc.code in {"forbidden", "not_found"}:
                    pending_path().unlink(missing_ok=True)
                raise
            pending_path().unlink(missing_ok=True)
            return {"connection": pending["connection"], "url": client.url, "identity": identity}
        finally:
            client.close()
    connections = config.load()["connections"]
    name = args.name or options.connection or config.selected() or "default"
    saved = connections.get(name, {})
    url = options.url or saved.get("url") or os.environ.get("MEMOS_URL")
    if not url and sys.stdin.isatty():
        url = input("Hosted Mem OS URL: ").strip()
    if not url:
        raise ClientError("Say which server: memos login --url https://your-memory-server")
    client = public_client(options, url, saved, factory)
    try:
        pending = begin(client, browser=args.browser)
        if args.start:
            config.private_write(pending_path(), json.dumps({**pending, "connection": name}) + "\n")
            return {
                "approve_url": pending["approve_url"],
                "user_code": pending["user_code"],
                "expires_at": pending["expires_at"],
                "next": "memos login --finish",
            }
        identity = finish(client, pending, name, args.wait)
        return {"connection": name, "url": client.url, "identity": identity}
    finally:
        client.close()


def logout(args, options, factory):
    """Revoke this machine's key and forget it. The address stays for next time."""
    data = config.load()
    name = args.name or options.connection or config.selected()
    saved = data["connections"].get(name)
    if not saved:
        raise ClientError("Not logged in; see memos connections list.")
    if not saved.get("key"):
        return {"connection": name, "logged_out": True}
    client = open_connection(saved, timeout=options.timeout, factory=factory)
    try:
        key_id = saved.get("key_id")
        if not key_id:
            prefix = saved["key"].split("_", 2)[1:2]
            key_id = next(
                (
                    key.get("id")
                    for key in client.get("/v1/api-keys").get("items", [])
                    if [key.get("key_prefix")] == prefix
                ),
                None,
            )
        if key_id:
            client.request("DELETE", f"/v1/api-keys/{key_id}")
    except ClientError as exc:
        # Already revoked is what was wanted. Anything else leaves a live key
        # behind, so say so rather than forget the only copy of it.
        if exc.code not in {"authentication", "not_found"}:
            raise
    finally:
        client.close()
    data["connections"][name] = {**saved, "key": None, "key_id": None}
    config.save(data)
    return {"connection": name, "logged_out": True}
