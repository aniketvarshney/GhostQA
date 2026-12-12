from pathlib import Path

import pytest

from backend.app.browser.checks import inspect
from backend.app.browser.manager import chromium, isolated
from backend.app.browser.tools import BrowserTools
from backend.app.config import Settings
from backend.app.schemas import Decision, RunRequest
from backend.app.security import Scope, ScopeError


def action(tool, value="", ref=""):
    return Decision(tool=tool, value=value, ref=ref, reason="Exercise browser tool")


def settings():
    return Settings(_env_file=None, groq_api_key="", dev_loopback=True, allowed_hosts=["127.0.0.1"])


async def test_scope(demo):
    with pytest.raises(ScopeError):
        await Scope.create(demo, [], Settings(allowed_hosts=["127.0.0.1"], dev_loopback=False))
    with pytest.raises(ScopeError):
        await Scope.create(demo, ["http://127.0.0.1:12/page"], settings())
    scope = await Scope.create(demo, [], settings())
    assert not scope.allows("https://127.0.0.1")
    assert not scope.allows(f"{demo.replace('://', '://other@')}")


async def test_real_browser_tools(demo, tmp_path):
    scope = await Scope.create(demo, [], settings())
    async with chromium() as browser, isolated(browser, scope, (390, 844)) as session:
        tools = BrowserTools(session, tmp_path)
        assert (await tools.run(action("navigate", demo))).ok
        observation = await tools.observation()
        guide = next(item for item in observation["elements"] if item["label"] == "Guides")
        assert (await tools.run(action("click_element", ref=guide["ref"]))).ok
        assert not (await tools.run(action("click_element", ref=guide["ref"]))).ok
        observation = await tools.observation()
        link = next(
            item for item in observation["elements"] if item["label"] == "Open the setup guide"
        )
        assert (await tools.run(action("click_element", ref=link["ref"]))).ok
        findings = await inspect(session, RunRequest(url=demo, authorized=True), 0, True)
        assert any(item["code"] == "navigation" and item["status"] == 404 for item in findings)
        result = await tools.run(action("capture_screenshot"))
        assert (Path(tmp_path) / result.data["screenshot"]).read_bytes().startswith(b"\x89PNG")
        assert not (await tools.run(action("navigate", "https://example.com"))).ok


async def test_dropdown_observation_reflects_selection(demo, tmp_path):
    scope = await Scope.create(demo, [], settings())
    async with chromium() as browser, isolated(browser, scope, (390, 844)) as session:
        tools = BrowserTools(session, tmp_path)
        assert (await tools.run(action("navigate", f"{demo}/__test__/dropdown"))).ok
        dropdown = (await tools.observation())["elements"][0]
        assert [option["label"] for option in dropdown["options"] if option["selected"]] == [
            "Standard"
        ]
        assert (await tools.run(action("select_option", "Express", dropdown["ref"]))).ok
        dropdown = (await tools.observation())["elements"][0]
        assert [option["label"] for option in dropdown["options"] if option["selected"]] == [
            "Express"
        ]


async def test_redirect_and_approval(demo, tmp_path):
    scope = await Scope.create(demo, [], settings())
    async with chromium() as browser, isolated(browser, scope, (390, 844)) as session:
        tools = BrowserTools(session, tmp_path)
        assert (await tools.run(action("navigate", f"{demo}/wizard-next"))).ok
        assert session.page.url.endswith("/missing")
        assert (await tools.run(action("navigate", f"{demo}/form"))).ok
        initial = await tools.observation()
        by_label = {item["label"]: item["ref"] for item in initial["elements"]}
        assert (await tools.run(action("fill_input", "email", by_label["Email"]))).ok
        submit = action("click_element", ref=by_label["Save profile"])
        assert (await tools.run(submit)).error == "Human approval required"
        assert (await tools.run(submit, approved=True)).ok
        assert "Profile saved" in await session.page.title()


class MockProvider:
    """Explicit test double. Browser actions and evidence remain real."""

    requests = 0
    tokens = 0
    errors = 0

    async def ask(self, schema, task, context, *, reason):
        from backend.app.schemas import Plan, Review, Summary

        self.requests += 1
        if schema is Plan:
            return Plan(goals=[{"title": "Explore guides", "criterion": "Links load"}])
        if schema is Review:
            return Review(assessment="supported")
        if schema is Summary:
            return Summary(summary="Mock-assisted browser integration")
        for label in ("Open the setup guide", "Guides"):
            match = next(
                (item for item in context["page"]["elements"] if item["label"] == label), None
            )
            if match:
                return action("click_element", ref=match["ref"])
        return action("complete")


async def test_langgraph_replay(demo, tmp_path):
    class EvidenceOnlyVerification(MockProvider):
        async def ask(self, schema, task, context, *, reason):
            assert reason != "verification", "A replayed advertised 404 is conclusive"
            return await super().ask(schema, task, context, reason=reason)

    from backend.app.orchestration import Workflow

    request = RunRequest(url=demo, authorized=True, max_steps=8)
    config = settings()
    config.artifacts = tmp_path
    scope = await Scope.create(demo, [], config)
    events = []

    async def emit(kind, detail):
        events.append((kind, detail))

    async def decline(_):
        return False

    report = await Workflow(
        config,
        request,
        scope,
        "test",
        emit,
        decline,
        provider=EvidenceOnlyVerification(),
    ).run()
    assert report["status"] == "completed", report
    finding = next(item for item in report["findings"] if item["code"] == "navigation")
    assert finding["status"] == "confirmed"
    assert finding["attempts"][0]["result"] == "reproduced"
    assert finding["regression"]["validation"] == "syntax validated"
    assert any(kind == "observation" and detail["screenshot"] for kind, detail in events)


async def test_workshop_demo_replays_broken_guide_without_ai(demo, tmp_path, monkeypatch):
    from backend.app.orchestration import Workflow
    from backend.app.security import origin, parse_url

    monkeypatch.setattr("backend.app.security.WORKSHOP_DEMO_ORIGIN", origin(parse_url(demo)))
    config = settings()
    config.demo_only = True
    config.allow_workshop_loopback = True
    config.artifacts = tmp_path
    request = RunRequest(
        url=f"{demo}/case/guide",
        authorized=True,
        mode="deterministic",
        objective="Open the advertised setup guide and check whether it loads.",
        max_steps=6,
    )
    scope = await Scope.create(request.url, [], config)

    async def emit(_kind, _detail):
        pass

    async def decline(_):
        return False

    report = await Workflow(config, request, scope, "test", emit, decline).run()
    assert report["status"] == "completed"
    finding = next(item for item in report["findings"] if item["code"] == "navigation")
    assert finding["status"] == "confirmed"
    assert finding["attempts"][0]["result"] == "reproduced"
    assert finding["regression"]["validation"] == "syntax validated"


async def test_sandbox_credentials_and_redirect(demo, tmp_path):
    from backend.app.schemas import Credentials

    credentials = Credentials(username="student@example.test", password="workshop-test")
    scope = await Scope.create(demo, [], settings())
    async with (
        chromium() as browser,
        isolated(
            browser,
            scope,
            (390, 844),
            ("student@example.test", "workshop-test"),
        ) as session,
    ):
        tools = BrowserTools(session, tmp_path, credentials)
        assert (await tools.run(action("navigate", f"{demo}/login"))).ok
        by_label = {item["label"]: item["ref"] for item in (await tools.observation())["elements"]}
        assert (await tools.run(action("fill_input", "test-user", by_label["Email"]))).ok
        assert (await tools.run(action("fill_input", "test-password", by_label["Password"]))).ok
        assert (await tools.run(action("click_element", ref=by_label["Sign in"]), approved=True)).ok
        assert session.page.url.endswith("/account")
        assert (await tools.run(action("capture_screenshot"))).data == {"suppressed": True}


@pytest.mark.parametrize("follow_href", [False, True])
async def test_generated_regression_is_red_then_green(demo, tmp_path, follow_href):
    from backend.app.orchestration import Workflow
    from benchmarks.demo import app
    from benchmarks.evaluator import validate_regression

    async def discard(kind, detail):
        pass

    async def decline(detail):
        return False

    config = settings()
    config.artifacts = tmp_path
    request = RunRequest(url=f"{demo}/case/guide", authorized=True, max_steps=6)
    scope = await Scope.create(request.url, [], config)

    class GuideProvider(MockProvider):
        async def ask(self, schema, task, context, *, reason):
            result = await super().ask(schema, task, context, reason=reason)
            if follow_href and schema is Decision and result.tool == "click_element":
                target = next(
                    item["href"]
                    for item in context["page"]["elements"]
                    if item["ref"] == result.ref
                )
                return action("navigate", value=target)
            return result

    report = await Workflow(
        config, request, scope, "regression", discard, decline, provider=GuideProvider()
    ).run()
    source = report["findings"][0]["regression"]["source"]
    path = tmp_path / "test_guide_regression.py"
    assert await validate_regression(source, path) == "assertion failed"
    app.state.fixed_guide = True
    try:
        assert await validate_regression(source, path) == "passed"
    finally:
        app.state.fixed_guide = False


async def test_streamlit_transport_requires_exact_development_origin(demo):
    config = settings()
    config.dev_streamlit_origins = [demo]
    scope = await Scope.create(demo, [], config)
    assert scope.allows_streamlit_socket(demo.replace("http:", "ws:") + "/_stcore/stream")
    assert not scope.allows_streamlit_socket(demo.replace("http:", "ws:") + "/another-socket")
    assert not scope.allows_streamlit_socket("ws://127.0.0.1:1/_stcore/stream")
    assert not (await Scope.create(demo, [], settings())).allows_streamlit_socket(
        demo.replace("http:", "ws:") + "/_stcore/stream"
    )

    async with chromium(scope) as browser, isolated(browser, scope, (390, 844)) as session:
        await session.page.goto(demo)
        exchange = """path => new Promise(resolve => {
            const socket = new WebSocket('ws://' + location.host + path);
            const timer = setTimeout(() => { socket.close(); resolve('timeout'); }, 2000);
            socket.onopen = () => socket.send('ping');
            socket.onclose = () => { clearTimeout(timer); resolve('closed'); };
            socket.onmessage = event => {
                clearTimeout(timer);
                resolve(event.data);
                socket.close();
            };
        })"""
        assert await session.page.evaluate(exchange, "/_stcore/stream") == "pong"
        assert await session.page.evaluate(exchange, "/another-socket") == "closed"


async def test_routed_run_advances_after_confirmed_broken_link(demo, tmp_path):
    from backend.app.orchestration import Workflow
    from backend.app.schemas import Plan

    class WorkshopProvider(MockProvider):
        async def ask(self, schema, task, context, *, reason):
            if schema is Plan:
                return Plan(
                    goals=[
                        {"title": "Setup wizard", "criterion": "The advertised next step loads"},
                        {"title": "Catalog", "criterion": "Catalog data loads"},
                    ]
                )
            if schema is not Decision:
                return await super().ask(schema, task, context, reason=reason)
            url = context["page"]["url"].rstrip("/")
            goal = context["goal"]["title"]
            labels = {
                (demo, "Setup wizard"): "Setup wizard",
                (f"{demo}/wizard", "Setup wizard"): "Continue setup",
                (f"{demo}/missing", "Catalog"): "Workshop",
                (demo, "Catalog"): "Catalog",
            }
            if url == f"{demo}/catalog":
                if not any(x["label"] == "Load catalog" for x in context["recent_actions"]):
                    label = "Load catalog"
                else:
                    return action("complete")
            else:
                label = labels[(url, goal)]
            ref = next(
                element["ref"]
                for element in context["page"]["elements"]
                if element["label"] == label
            )
            return action("click_element", ref=ref)

    async def discard(*_):
        pass

    async def decline(_):
        return False

    config = settings()
    config.artifacts = tmp_path
    request = RunRequest(
        url=demo, authorized=True, objective="Check wizard and catalog", max_steps=12
    )
    scope = await Scope.create(demo, [], config)
    report = await Workflow(
        config, request, scope, "advance", discard, decline, provider=WorkshopProvider()
    ).run()
    assert [(item["code"], item["status"]) for item in report["findings"]] == [
        ("navigation", "confirmed"),
        ("api", "confirmed"),
    ]
    assert report["coverage"]["completed"] == 2


async def test_browser_preserves_repeated_headers_and_distinct_cookies(demo):
    scope = await Scope.create(demo, [], settings())
    async with chromium(scope) as browser, isolated(browser, scope, (390, 844)) as session:
        response = await session.page.goto(f"{demo}/__test__/headers")
        assert response is not None and response.ok
        assert await response.header_value("server-timing") == "edge;dur=1, origin;dur=2"
        assert await session.page.title() == "Repeated headers"
        cookies = await session.page.context.cookies(demo)
        assert {cookie["name"]: cookie["value"] for cookie in cookies} == {
            "first": "one",
            "second": "two",
        }


async def test_browser_allows_read_only_cors_preflight(demo):
    from benchmarks.evaluator import local_demo

    async with local_demo() as api:
        scope = await Scope.create(demo, [api], settings())
        async with chromium(scope) as browser, isolated(browser, scope, (390, 844)) as session:
            await session.page.goto(demo)
            endpoint = f"{api}/__test__/catalog"
            fetch = """async ([url, method]) => {
                try {
                    const response = await window.fetch(url, {
                        method, headers: {"X-Catalog-Test": "fixture"}
                    });
                    return await response.text();
                } catch {
                    return "blocked";
                }
            }"""
            assert await session.page.evaluate(fetch, [endpoint, "GET"]) == "catalog"
            assert await session.page.evaluate(fetch, [f"{endpoint}?write=1", "PUT"]) == "blocked"
