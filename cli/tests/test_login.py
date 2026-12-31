import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from memos_cli import cli, config, login
from memos_cli.client import Client


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMOS_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    for name in ("MEMOS_CONNECTION", "MEMOS_URL", "MEMOS_API_KEY", "MEMOS_WORKSPACE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(login.time, "sleep", lambda _: None)


class Server:
    """Answers polls from a script and records what it was sent."""

    def __init__(self, monkeypatch, *answers):
        self.answers = list(answers)
        self.seen = []
        self.opened = []
        monkeypatch.setattr(login.webbrowser, "open", self.opened.append)
        monkeypatch.setattr(
            cli,
            "Client",
            lambda url, key, **kw: Client(
                url, key, transport=httpx.MockTransport(lambda request: self.handle(request)), **kw
            ),
        )

    def handle(self, request):
        self.seen.append(request)
        path = request.url.path
        if path == "/v1/auth/device":
            expires = datetime.now(UTC) + timedelta(minutes=10)
            return httpx.Response(
                201,
                json={
                    "device_secret": "the-device-secret",
                    "user_code": "BCDF-GHJK",
                    "approve_path": "/ui/device#BCDF-GHJK",
                    "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "poll_seconds": 3,
                },
            )
        if path == "/v1/auth/device/token":
            status, body = self.answers.pop(0)
            return httpx.Response(status, json=body)
        return httpx.Response(200, json={"handle": "alice"})


PENDING = (200, {"status": "pending", "token": None, "key_id": None})
APPROVED = (200, {"status": "approved", "token": "mk_ab_secret", "key_id": "key-1"})
URL = ("--url", "https://memory.example")


def invoke(capsys, *args):
    code = cli.main([*args, "--json"])
    captured = capsys.readouterr()
    return code, json.loads(captured.out), captured.out + captured.err


def test_login_waits_through_a_blip_and_keeps_the_key_private(monkeypatch, capsys):
    server = Server(monkeypatch, PENDING, (503, {"detail": "restarting"}), APPROVED)
    code, out, printed = invoke(capsys, "login", *URL)
    assert code == 0 and out["data"]["identity"] == {"handle": "alice"}
    assert "BCDF-GHJK" in printed
    assert "mk_ab_secret" not in printed and "the-device-secret" not in printed
    assert server.opened == ["https://memory.example/ui/device#BCDF-GHJK"]
    assert config.resolve()["key"] == "mk_ab_secret"
    assert (config.config_dir() / "connections.json").stat().st_mode & 0o077 == 0


def test_an_agent_starts_passes_the_link_on_and_finishes(monkeypatch, capsys):
    Server(monkeypatch, PENDING, APPROVED)
    code, out, printed = invoke(capsys, "login", "--start", *URL)
    assert code == 0 and out["data"]["next"] == "memos login --finish"
    assert "the-device-secret" not in printed
    assert login.pending_path().stat().st_mode & 0o077 == 0
    code, out, _ = invoke(capsys, "login", "--finish", "--wait", "0")
    assert code == 8 and login.pending_path().exists()
    assert invoke(capsys, "login", "--finish")[0] == 0
    assert not login.pending_path().exists()
    assert config.resolve()["key"] == "mk_ab_secret"


def test_a_refusal_saves_nothing(monkeypatch, capsys):
    Server(monkeypatch, (200, {"status": "denied"}))
    assert invoke(capsys, "login", *URL)[0] == 4
    assert config.load()["connections"] == {}


def test_logout_revokes_the_key_and_keeps_it_when_the_server_cannot(monkeypatch, capsys):
    server = Server(monkeypatch, APPROVED)
    invoke(capsys, "login", *URL)
    healthy = server.handle
    server.handle = lambda request: httpx.Response(503, json={"detail": "down"})
    assert invoke(capsys, "logout")[0] == 7
    assert config.resolve()["key"] == "mk_ab_secret"
    server.handle = healthy
    assert invoke(capsys, "logout")[0] == 0
    assert (server.seen[-1].method, server.seen[-1].url.path) == ("DELETE", "/v1/api-keys/key-1")
    assert config.resolve()["key"] is None
    assert config.resolve()["url"] == "https://memory.example"


def test_a_repository_names_its_workspace_and_a_flag_overrides_it(monkeypatch, capsys, tmp_path):
    server = Server(monkeypatch, APPROVED)
    invoke(capsys, "login", *URL)
    assert "X-Memkit-Workspace" not in server.seen[-1].headers
    (tmp_path / ".memkit.toml").write_text('[memkit]\nworkspace="acme"\n')
    invoke(capsys, "whoami")
    assert server.seen[-1].headers["X-Memkit-Workspace"] == "acme"
    invoke(capsys, "whoami", "--in", "personal")
    assert server.seen[-1].headers["X-Memkit-Workspace"] == "personal"
