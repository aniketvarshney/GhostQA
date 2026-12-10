import asyncio
import socket

import httpx
import pytest

from backend.app.config import WORKSHOP_DEMO_URL, Settings
from backend.app.main import create_app
from backend.app.security import Scope, ScopeError


def settings():
    return Settings(
        _env_file=None, demo_only=True, allow_workshop_loopback=True, allowed_hosts=["127.0.0.1"]
    )


async def test_demo_scope_is_fixed_to_workshop_port():
    config = settings()
    scope = await Scope.create(WORKSHOP_DEMO_URL, [], config)
    assert scope.allows("http://127.0.0.1:8765/case-end/missing")
    assert not scope.allows("http://127.0.0.1:8000/health")
    with pytest.raises(ScopeError, match="Workshop demo origin"):
        await Scope.create(WORKSHOP_DEMO_URL, ["http://127.0.0.1:8000"], config)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"url": "https://example.com"}, "bundled Workshop"),
        ({"scope": ["http://127.0.0.1:8000"]}, "bundled Workshop"),
        ({"credentials": {"username": "test", "password": "test"}}, "bundled Workshop"),
        ({"mode": "routed"}, "AI mode is disabled"),
    ],
)
async def test_public_demo_rejects_custom_scope_and_credentials(overrides, message):
    app = create_app(settings())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://test",
    ) as client:
        response = await client.post(
            "/api/runs",
            json={
                "url": WORKSHOP_DEMO_URL,
                "mode": "deterministic",
                "authorized": True,
                **overrides,
            },
        )
    assert response.status_code == 422
    assert message in response.json()["error"]


async def test_private_deployment_accepts_allowlisted_public_hostname_and_blocks_private(
    monkeypatch,
):
    config = settings()
    config.demo_only = False
    config.allowed_hosts += ["staging.example", "private.example"]
    loop = asyncio.get_running_loop()
    resolve = loop.getaddrinfo

    async def getaddrinfo(host, port, **kwargs):
        addresses = {"staging.example": "93.184.215.14", "private.example": "10.0.0.2"}
        if host not in addresses:
            return await resolve(host, port, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addresses[host], port))]

    monkeypatch.setattr(loop, "getaddrinfo", getaddrinfo)
    scope = await Scope.create("https://staging.example/about", [], config)
    assert scope.allows("https://staging.example/contact")
    assert not scope.allows("http://staging.example:8000")
    assert not scope.allows("https://other.example")
    with pytest.raises(ScopeError, match="server allowlist"):
        await Scope.create("https://other.example", [], config)
    with pytest.raises(ScopeError, match="disallowed network address"):
        await Scope.create("https://private.example", [], config)
    with pytest.raises(ScopeError, match="disallowed network address"):
        await Scope.create("http://127.0.0.1:8000/health", [], config)
    assert (await Scope.create(WORKSHOP_DEMO_URL, [], config)).allows(WORKSHOP_DEMO_URL)
