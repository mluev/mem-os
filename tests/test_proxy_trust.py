"""Only a trusted proxy may say who the client is.

The login limiter counts per address, so a caller who can invent one through
`X-Forwarded-For` is not limited per address at all.
"""

from __future__ import annotations

import argparse
import asyncio
import re
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from pydantic import ValidationError
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from memkit import cli
from memkit.config import Settings

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Settings.model_fields["trusted_proxies"].default


def _image_default() -> str:
    match = re.search(r"MEMKIT_TRUSTED_PROXIES=(\S+)", (ROOT / "Dockerfile").read_text())
    assert match
    return Settings(trusted_proxies=match.group(1)).trusted_proxies


def _client_seen(trusted: str, peer: str, forwarded: str) -> str:
    seen: list[str] = []

    async def app(scope: Any, _receive: Any, _send: Any) -> None:
        seen.append(scope["client"][0])

    scope = {
        "type": "http",
        "scheme": "http",
        "client": (peer, 1234),
        "headers": [(b"x-forwarded-for", forwarded.encode())],
    }
    asyncio.run(ProxyHeadersMiddleware(app, trusted_hosts=trusted)(scope, None, None))  # type: ignore[arg-type]
    return seen[0]


def test_a_direct_caller_cannot_invent_an_address() -> None:
    for trusted in (DEFAULT, _image_default()):
        assert _client_seen(trusted, "203.0.113.9", "1.1.1.1") == "203.0.113.9"


def test_the_image_reads_the_client_from_its_proxy() -> None:
    assert _client_seen(_image_default(), "172.18.0.5", "198.51.100.7") == "198.51.100.7"


def test_an_address_the_client_prepended_is_ignored() -> None:
    forwarded = "1.1.1.1, 198.51.100.7"
    assert _client_seen(_image_default(), "172.18.0.5", forwarded) == "198.51.100.7"


@pytest.mark.parametrize("value", ["*", "0.0.0.0/0", "::/0", "127.0.0.1,*", "proxy"])
def test_trusting_everyone_or_a_typo_is_refused(value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(trusted_proxies=value)


def test_serve_passes_the_setting_to_uvicorn() -> None:
    settings = Settings(trusted_proxies="10.1.2.3, 127.0.0.1")
    with patch.object(cli, "get_settings", lambda: settings), patch("uvicorn.run") as run:
        assert cli.cmd_serve(argparse.Namespace(reload=False)) == 0
    assert run.call_args.kwargs["forwarded_allow_ips"] == "10.1.2.3,127.0.0.1"


def test_compose_publishes_only_on_loopback() -> None:
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    published = {name: s["ports"] for name, s in services.items() if "ports" in s}
    assert published == {"app": ["127.0.0.1:8077:8077"]}
