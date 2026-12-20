"""Home Assistant Ingress: the page learns its address, and Ingress is trusted.

The Supervisor proxies the sidebar panel to the app with the
``/api/hassio_ingress/<token>`` prefix stripped and named in ``X-Ingress-Path``.
The daemon writes that prefix into index.html as ``<base href>``; requests that
came through the proxy (peer = the Supervisor's address, header present) count
as having presented the API token.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from netadmin.server.auth import ApiTokenAuthMiddleware
from netadmin.server.ingress import INGRESS_PEER_ENV, ingress_path, is_trusted_ingress, render_index
from netadmin.server.main import create_app

PREFIX = "/api/hassio_ingress/AbC-123_xyz"
SUPERVISOR = "172.30.32.2"
TOKEN = "s3cret-token"


def _scope(path_header: str | None = None, peer: str = SUPERVISOR) -> dict[str, Any]:
    headers = [] if path_header is None else [(b"x-ingress-path", path_header.encode())]
    return {"type": "http", "headers": headers, "client": (peer, 40000)}


@pytest.mark.parametrize(
    "raw, expected",
    [
        (PREFIX, PREFIX),
        (PREFIX + "/", PREFIX),
        (None, ""),
        ("", ""),
        ("/somewhere/else", ""),
        ("/api/hassio_ingress/", ""),
        ("/api/hassio_ingress/../../etc", ""),
        ('/api/hassio_ingress/x"><script>', ""),
        ("javascript:alert(1)", ""),
    ],
)
def test_ingress_path_accepts_only_the_supervisors_shape(raw, expected) -> None:
    assert ingress_path(_scope(raw)) == expected


def test_render_index_puts_the_base_first_in_head() -> None:
    page = (
        '<!doctype html><html><head>\n<meta charset="UTF-8" /><script src="./assets/a.js"></script>'
    )
    out = render_index(page, PREFIX)
    head = out.index("<head>")
    assert out.index(f'<base href="{PREFIX}/" />') > head
    assert out.index("<base") < out.index("<meta") < out.index("./assets/a.js")
    assert '<base href="/" />' in render_index(page, "")


def _dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>netadmin</title>"
        '<script type="module" src="./assets/app.js"></script></head></html>'
    )
    (dist / "assets" / "app.js").write_text("ok")
    (dist / "favicon.svg").write_text("<svg/>")
    return dist


def test_page_is_served_with_the_ingress_base(tmp_path, settings) -> None:
    settings.web_dist_path = str(_dist(tmp_path))
    with TestClient(create_app(settings)) as c:
        direct = c.get("/")
        assert '<base href="/" />' in direct.text
        assert direct.headers["cache-control"] == "no-cache"
        for path in ("/", "/issues/42", "/index.html"):
            page = c.get(path, headers={"X-Ingress-Path": PREFIX})
            assert f'<base href="{PREFIX}/" />' in page.text, path
        hostile = c.get("/", headers={"X-Ingress-Path": '/api/hassio_ingress/x"><b>'})
        assert '<base href="/" />' in hostile.text and "<b>" not in hostile.text
        # Files and the API are unaffected: the Supervisor strips the prefix.
        assert c.get("/assets/app.js", headers={"X-Ingress-Path": PREFIX}).text == "ok"
        assert c.get("/favicon.svg").text == "<svg/>"
        assert c.get("/api/health", headers={"X-Ingress-Path": PREFIX}).status_code == 200


def test_trust_needs_the_configured_peer_and_the_header(monkeypatch) -> None:
    monkeypatch.delenv(INGRESS_PEER_ENV, raising=False)
    assert not is_trusted_ingress(_scope(PREFIX))  # outside Home Assistant: never
    monkeypatch.setenv(INGRESS_PEER_ENV, SUPERVISOR)
    assert is_trusted_ingress(_scope(PREFIX))
    assert not is_trusted_ingress(_scope(None))  # the Supervisor, but not via Ingress
    assert not is_trusted_ingress(_scope(PREFIX, peer="198.51.100.7"))  # LAN client forging it
    assert not is_trusted_ingress({"type": "http", "headers": [], "client": None})


async def _ok_app(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _client(mw: Any, peer: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=mw, client=(peer, 40000))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.asyncio
async def test_ingress_requests_act_without_the_token(monkeypatch) -> None:
    monkeypatch.setenv(INGRESS_PEER_ENV, SUPERVISOR)
    mw = ApiTokenAuthMiddleware(_ok_app, token=TOKEN)
    via = {"X-Ingress-Path": PREFIX}
    async with _client(mw, SUPERVISOR) as c:
        assert (await c.post("/api/issues/1/ack", headers=via)).status_code == 200
        assert (await c.post("/api/issues/1/fix/apply", headers=via)).status_code == 200
        assert (await c.get("/api/system/token", headers=via)).status_code == 200
        assert (await c.post("/api/issues/1/ack")).status_code == 401  # no header
    async with _client(mw, "198.51.100.7") as c:
        assert (await c.post("/api/issues/1/ack", headers=via)).status_code == 401
        ok = await c.post("/api/issues/1/ack", headers={"Authorization": f"Bearer {TOKEN}"})
        assert ok.status_code == 200


@pytest.mark.asyncio
async def test_ingress_does_not_unlock_mutations_with_no_token_configured(monkeypatch) -> None:
    """Controller writes stay off until a token exists, Ingress or not."""
    monkeypatch.setenv(INGRESS_PEER_ENV, SUPERVISOR)
    mw = ApiTokenAuthMiddleware(_ok_app, token=None)
    async with _client(mw, SUPERVISOR) as c:
        r = await c.post("/api/issues/1/fix/apply", headers={"X-Ingress-Path": PREFIX})
        assert r.status_code == 403


@pytest.mark.asyncio
async def test_ingress_trust_is_off_without_the_peer_setting(monkeypatch) -> None:
    monkeypatch.delenv(INGRESS_PEER_ENV, raising=False)
    mw = ApiTokenAuthMiddleware(_ok_app, token=TOKEN)
    async with _client(mw, SUPERVISOR) as c:
        r = await c.post("/api/issues/1/ack", headers={"X-Ingress-Path": PREFIX})
        assert r.status_code == 401
