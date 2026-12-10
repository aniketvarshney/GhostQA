import json
import os
from uuid import uuid4

import httpx
import pytest

from backend.app.main import create_app
from backend.app.orchestration import Workflow

from .test_browser import MockProvider, settings

DATABASE = os.environ.get("GHOSTQA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE, reason="Set GHOSTQA_TEST_DATABASE_URL to a migrated test database"
)


@pytest.fixture
async def client(tmp_path):
    config = settings()
    config.database_url = DATABASE
    config.artifacts = tmp_path
    app = create_app(config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield client


async def test_persisted_report_evidence_and_resumable_stream(client, demo):
    response = await client.post(
        "/api/runs",
        json={
            "url": f"{demo}/case/guide",
            "authorized": True,
            "mode": "deterministic",
            "max_steps": 4,
        },
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    base = f"/api/runs/{run_id}"
    events = await client.get(base + "/events")
    rows = [json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")]
    assert rows[-1]["kind"] == "finished"
    assert rows[-1]["detail"]["status"] == "completed"
    replay = await client.get(base + "/events", headers={"Last-Event-ID": str(rows[-2]["id"])})
    assert replay.text.count("data: ") == 1
    report = (await client.get(base + "/report")).json()
    assert report["coverage"]["visited"]
    assert (await client.get(base + "/bugs")).json()[0]["code"] == "navigation"
    screenshot = next(row["detail"]["screenshot"] for row in rows if row["kind"] == "observation")
    img = await client.get(f"{base}/artifacts/{screenshot}")
    assert img.content.startswith(b"\x89PNG")
    assert (await client.get("/api/metrics")).status_code == 200
    assert (await client.get("/health")).json() == {"status": "ok"}
    assert (await client.get(f"/api/runs/{uuid4()}")).status_code == 404


async def test_validation_and_cancel(client, demo):
    unconfirmed = await client.post("/api/runs", json={"url": demo, "authorized": False})
    assert unconfirmed.status_code == 422
    unauthorized_origin = await client.post(
        "/api/runs",
        headers={"Origin": "https://unapproved.example"},
        json={"url": demo},
    )
    assert unauthorized_origin.status_code == 403
    missing_key = await client.post("/api/runs", json={"url": demo, "authorized": True})
    assert missing_key.status_code == 503
    create = await client.post(
        "/api/runs",
        json={
            "url": demo,
            "authorized": True,
            "mode": "deterministic",
            "max_steps": 40,
        },
    )
    base = "/api/runs/" + create.json()["id"]
    assert (await client.post(base + "/cancel")).status_code == 202
    result = await client.get(base + "/events")
    assert '"status": "cancelled"' in result.text
    assert (await client.post(base + "/cancel")).status_code == 409


async def test_confirmed_result_and_regression_persist(demo, tmp_path, monkeypatch):
    class LocalWorkflow(Workflow):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs, provider=MockProvider())

    monkeypatch.setattr("backend.app.service.Workflow", LocalWorkflow)
    config = settings()
    config.database_url = DATABASE
    config.artifacts = tmp_path
    from pydantic import SecretStr

    config.groq_api_key = SecretStr("local-test-double")
    app = create_app(config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        created = await client.post(
            "/api/runs",
            json={
                "url": demo,
                "authorized": True,
                "mode": "routed",
                "max_steps": 8,
            },
        )
        base = "/api/runs/" + created.json()["id"]
        stream = await client.get(base + "/events")
        assert '"status": "confirmed"' in stream.text
        findings = (await client.get(base + "/bugs")).json()
        regression = await client.get(f"{base}/regression-tests/{findings[0]['id']}")
        assert regression.status_code == 200
        assert "def test_ghostqa_regression" in regression.text
