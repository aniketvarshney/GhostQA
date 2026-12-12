"""Browser state and four-node LangGraph workflow for ordinary functional QA."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from playwright.async_api import Error
from playwright.async_api import TimeoutError as PlaywrightTimeout

from .browser.checks import inspect
from .browser.manager import chromium, isolated
from .browser.observer import identity
from .browser.tools import FIXTURES, BrowserTools
from .config import Settings
from .llm import EventSink, Groq, ModelBudget, ModelUnavailable
from .rate_limits import GroqRateLimits
from .regression import generate
from .schemas import VIEWPORTS, Concern, Decision, Plan, Review, RunRequest, Summary, ToolResult
from .security import Scope, ScopeError, redact

Approval = Callable[[dict], Awaitable[bool]]
MUTATIONS = {"navigate", "click_element", "fill_input", "select_option", "press_key", "go_back"}


class AgentState(TypedDict, total=False):
    run_id: str
    target: str
    authorized_scope: list[str]
    objective: str
    observation: dict
    plan: list[dict]
    active: int
    scenarios: list[dict]
    visited: list[str]
    discovered: dict[str, int]
    actions: list[dict]
    candidates: list[dict]
    findings: list[dict]
    step: int
    retries: int
    replay_steps: int
    status: str
    stop_reason: str
    route: str
    usage: dict
    viewport: str
    deadline: float


def decision(tool: str, reason: str, ref: str = "", value: str = "") -> Decision:
    return Decision(tool=tool, reason=reason, ref=ref, value=value)


def signature(candidate: dict) -> str:
    page = candidate["page"].rstrip("/")
    return hashlib.sha256(
        f"{page}|{candidate['category']}|{candidate['code']}|{candidate['key']}".encode()
    ).hexdigest()[:24]


class Workflow:
    def __init__(
        self,
        settings: Settings,
        request: RunRequest,
        scope: Scope,
        run_id: str,
        emit: EventSink,
        approval: Approval,
        provider=None,
        rate_limits: GroqRateLimits | None = None,
    ):
        self.settings = settings
        self.request = request
        self.scope = scope
        self.run_id = run_id
        self.emit = emit
        self.approval = approval
        self.artifacts: Path = settings.artifacts / run_id
        self.secret_values = (
            (
                request.credentials.username.get_secret_value(),
                request.credentials.password.get_secret_value(),
            )
            if request.credentials
            else ()
        )
        self.secrets = (*self.secret_values, FIXTURES["invalid-password"])
        self.start = monotonic()
        deadline = self.start + request.max_seconds
        self.provider = provider or Groq(
            settings,
            emit,
            single=request.mode == "single",
            deadline=deadline,
            rate_limits=rate_limits,
        )
        self.state: AgentState = {
            "run_id": run_id,
            "target": request.url,
            "authorized_scope": sorted(
                f"{scheme}://{host}:{port}" for scheme, host, port in scope.origins
            ),
            "objective": redact(request.objective, self.secrets, 1600),
            "observation": {},
            "plan": [],
            "active": 0,
            "scenarios": [],
            "visited": [],
            "discovered": {request.url.rstrip("/"): 0},
            "actions": [],
            "candidates": [],
            "findings": [],
            "step": 0,
            "retries": 0,
            "replay_steps": 0,
            "status": "running",
            "stop_reason": "",
            "usage": {},
            "route": "execute",
            "deadline": deadline,
        }
        self.replayed: set[tuple[str, str]] = set()
        self.trace: list[dict] = []
        self.clicked: set[tuple[str, str]] = set()
        self.viewport_visited: set[str] = set()
        self.failed = 0
        self.recovered = 0
        self.replans = 0
        self.concerns = 0
        self.summary = ""
        self.limited = False
        self.linked = False
        self.model_problem = ""
        self.model_limited = False

    async def run(self) -> dict:
        try:
            async with asyncio.timeout(self.request.max_seconds), AsyncExitStack() as stack:
                self.browser = await stack.enter_async_context(chromium(self.scope))
                viewports = list(dict.fromkeys(self.request.viewports))[: self.request.max_steps]
                for index, viewport in enumerate(viewports):
                    remaining = self.request.max_steps - self.state["step"]
                    self.step_limit = self.state["step"] + max(
                        1, remaining // (len(viewports) - index)
                    )
                    self.state.update(
                        viewport=viewport, active=0, plan=[], retries=0, route="execute"
                    )
                    self.trace, self.clicked, self.viewport_visited = [], set(), set()
                    self.replans = 0
                    self.linked = False
                    async with isolated(
                        self.browser,
                        self.scope,
                        self.dimensions(),
                        self.secrets,
                    ) as session:
                        self.tools = BrowserTools(session, self.artifacts, self.request.credentials)
                        result = await self.tools.run(
                            decision("navigate", "Open starting page", value=self.request.url)
                        )
                        if not result.ok:
                            raise ScopeError(result.error or "Starting page did not load")
                        if self.scope.streamlit_origin:
                            try:
                                await session.page.locator(
                                    '[data-testid="stMain"] :is(input, button):visible'
                                ).first.wait_for(timeout=4500)
                            except PlaywrightTimeout:
                                pass
                        await self.observe(0, screenshot=True)
                        if self.request.mode == "routed":
                            await self.run_graph(viewport)
                        else:
                            await self.run_baseline()
                        self.archive_plan()
                        if self.model_problem:
                            break
                if self.model_problem:
                    self.state["status"] = "limited" if self.model_limited else "failed"
                elif self.limited:
                    self.state["status"] = "limited"
                    self.state["stop_reason"] = "Action budget reached"
                else:
                    self.state["status"] = "completed"
        except TimeoutError:
            self.state.update(status="limited", stop_reason="Execution time budget exhausted")
        except asyncio.CancelledError:
            self.state.update(status="cancelled", stop_reason="Run cancelled")
        except (ScopeError, Error) as exc:
            message = (
                str(exc) if isinstance(exc, ScopeError) else "Chromium could not finish the run"
            )
            self.state.update(status="failed", stop_reason=message)
        return self.report()

    def dimensions(self) -> tuple[int, int]:
        viewport = self.state["viewport"]
        dimensions = self.request.viewport_sizes.get(viewport)
        return (dimensions.width, dimensions.height) if dimensions else VIEWPORTS[viewport]

    async def run_graph(self, viewport: str):
        graph = (
            StateGraph(AgentState)
            .add_node("planner", self.planner)
            .add_node("executor", self.executor)
            .add_node("approval", self.approve)
            .add_node("verifier", self.verifier)
            .add_node("reporter", self.reporter)
            .add_edge(START, "planner")
            .add_conditional_edges("planner", self.after, self.routes())
            .add_conditional_edges("executor", self.after, self.routes())
            .add_conditional_edges("approval", self.after, self.routes())
            .add_conditional_edges("verifier", self.after, self.routes())
            .add_edge("reporter", END)
            .compile(checkpointer=InMemorySaver())
        )
        await graph.ainvoke(
            self.state,
            {
                "configurable": {"thread_id": f"{self.run_id}:{viewport}"},
                "recursion_limit": 4 * self.request.max_steps + 16,
            },
        )

    @staticmethod
    def routes() -> dict:
        return {
            "plan": "planner",
            "execute": "executor",
            "verify": "verifier",
            "approve": "approval",
            "report": "reporter",
        }

    @staticmethod
    def after(state: AgentState) -> str:
        return state["route"]

    async def run_baseline(self):
        await self.planner(self.state)
        while self.state["route"] != "report":
            route = self.state["route"]
            if route == "verify":
                await self.verifier(self.state)
            elif route == "approve":
                await self.approve(self.state)
            else:
                await self.executor(self.state)
        await self.reporter(self.state)

    async def planner(self, state: AgentState) -> AgentState:
        self.state.update(state)
        self.archive_plan()
        if self.request.mode != "deterministic":
            try:
                plan = await self.provider.ask(
                    Plan,
                    "Propose up to four prioritized, executable QA scenarios. When the "
                    "operator supplies an objective, use one scenario per requested workflow "
                    "and omit unrelated checks.",
                    self.context(),
                    reason="replanning" if self.replans else "initial planning",
                )
                self.state["plan"] = [goal.model_dump() for goal in plan.goals]
            except ModelUnavailable as exc:
                self.model_problem = str(exc)
                self.model_limited = isinstance(exc, ModelBudget)
                self.state.update(route="report", stop_reason=self.model_problem)
                return self.snapshot()
        else:
            self.state["plan"] = [
                {
                    "title": "Inspect reachable workflows",
                    "criterion": "Visit observed links and exercise ordinary visible controls",
                }
            ]
        self.state.update(active=0, route="execute")
        await self.emit("plan", {"goals": self.state["plan"], "viewport": self.state["viewport"]})
        if self.state["candidates"]:
            self.state["route"] = "verify"
        return self.snapshot()

    def context(self) -> dict:
        observation = self.state["observation"]
        url = observation.get("url", "").rstrip("/")
        depth = self.state["discovered"].get(url, self.request.max_depth)
        return {
            "objective": self.state["objective"],
            "categories": self.request.categories,
            "viewport": self.state["viewport"],
            "page": {
                **observation,
                "elements": [
                    {key: value for key, value in item.items() if value}
                    for item in observation.get("elements", [])[:55]
                    if item["visible"]
                ],
            },
            "goal": self.goal(),
            "credentials_available": bool(self.request.credentials),
            "navigation_depth": depth,
            "max_depth": self.request.max_depth,
            "recent_findings": [
                {key: item[key] for key in ("code", "status", "page")}
                for item in self.state["findings"][-3:]
            ],
            "recent_actions": [
                {key: item.get(key) for key in ("tool", "label", "ok", "error")}
                for item in self.state["actions"][-5:]
            ],
        }

    def goal(self) -> dict:
        plan, index = self.state["plan"], self.state["active"]
        return plan[index] if index < len(plan) else {}

    async def executor(self, state: AgentState) -> AgentState:
        self.state.update(state)
        if self.state["step"] >= self.step_limit or self.model_problem:
            self.limited = not self.model_problem
            self.state.update(
                route="report", stop_reason=self.model_problem or "Action budget reached"
            )
            return self.snapshot()
        if self.request.mode == "deterministic":
            action = await self.next_deterministic()
        else:
            try:
                action = await self.provider.ask(
                    Decision,
                    "Choose one tool. For element actions, use a visible reference from this "
                    "page. For navigate, put the full known URL in value. Fill with one fixture name: "
                    "name, email, search, invalid-email, empty, number, invalid-user, "
                    "invalid-password, test-user, test-password. Use complete when a scenario "
                    "has been exercised, or replan when new evidence changes priorities. "
                    "Use the selected flag on dropdown options to verify the current selection. "
                    "Avoid repeating a workflow already covered by a confirmed finding. "
                    "Use a short action label as reason, without internal reasoning. If the "
                    "current page suggests a functional mismatch, optionally provide a concern "
                    "with an expected behavior and an exact quotation from visible page text.",
                    self.context(),
                    reason="repeated failure" if self.state["retries"] >= 2 else "routine",
                )
            except ModelUnavailable as exc:
                self.model_problem = str(exc)
                self.model_limited = isinstance(exc, ModelBudget)
                self.state.update(route="report", stop_reason=self.model_problem)
                return self.snapshot()
        if action.concern and self.concerns < 3 and "functional" in self.request.categories:
            concern = self.inferred_candidate(action.concern, self.state["observation"])
            if concern:
                evidence = await self.tools.run(
                    decision("capture_screenshot", "Capture candidate evidence")
                )
                await self.record_candidates([concern], evidence.data.get("screenshot"))
                if self.state["candidates"]:
                    self.concerns += 1
                    self.state["route"] = "verify"
                    return self.snapshot()
        if action.tool == "replan":
            if self.replans < 2 and self.request.mode == "routed":
                self.replans += 1
                self.state["route"] = "plan"
                return self.snapshot()
            action = decision("observe_page", "Refresh the page observation")
        if action.tool == "complete":
            return await self.complete()
        try:
            needs = await self.tools.needs_approval(action)
        except (ScopeError, Error):
            needs = False
        if needs and self.request.mode != "deterministic":
            self.pending_action = action
            self.state["route"] = "approve"
        else:
            await self.apply(action)
        return self.snapshot()

    def archive_plan(self):
        existing = {(item["viewport"], item["title"]) for item in self.state["scenarios"]}
        viewport = self.state["viewport"]
        self.state["scenarios"] = [
            *self.state["scenarios"],
            *(
                {"viewport": viewport, "title": goal["title"], "status": "incomplete"}
                for goal in self.state["plan"]
                if (viewport, goal["title"]) not in existing
            ),
        ]

    async def complete(self) -> AgentState:
        goal = self.goal()
        recorded = [
            item
            for item in self.state["actions"]
            if item["goal"] == goal.get("title") and item["viewport"] == self.state["viewport"]
        ]
        if goal:
            completed = self.request.mode == "deterministic" or any(
                item["ok"] and item["tool"] in MUTATIONS for item in recorded
            )
            result = {
                "title": goal["title"],
                "viewport": self.state["viewport"],
                "status": "completed" if completed else "incomplete",
            }
            self.state["scenarios"] = [
                *(
                    item
                    for item in self.state["scenarios"]
                    if (item["viewport"], item["title"]) != (result["viewport"], result["title"])
                ),
                result,
            ]
            await self.emit("scenario", result)
        self.state["active"] += 1
        self.state["route"] = "execute" if self.goal() else "report"
        if self.state["route"] == "report":
            self.state["stop_reason"] = "Scenario queue finished"
        return self.snapshot()

    async def next_deterministic(self) -> Decision:
        url = self.state["observation"]["url"]
        depth = self.state["discovered"].get(url.rstrip("/"), self.request.max_depth)
        for reference, element in self.tools.elements.items():
            label = element["label"]
            stamp = (url, element["href"] or element["selector"])
            if (
                stamp in self.clicked
                or not element["visible"]
                or element["disabled"]
                or element["submit"]
                or not label
            ):
                continue
            href = element["href"].rstrip("/")
            navigable = (
                href
                and self.scope.allows(href)
                and href not in self.viewport_visited
                and self.state["discovered"].get(href, 999) <= self.request.max_depth
            )
            if navigable or (
                element["role"] == "button" and not href and depth < self.request.max_depth
            ):
                choice = decision("click_element", "Exercise visible control", reference)
                self.clicked.add(stamp)
                if not await self.tools.needs_approval(choice):
                    return choice
        for href, depth in self.state["discovered"].items():
            if href not in self.viewport_visited and depth <= self.request.max_depth:
                return decision("navigate", "Visit discovered page", value=href)
        return decision("complete", "Reachable pages exercised")

    async def approve(self, state: AgentState) -> AgentState:
        self.state.update(state)
        action = self.pending_action
        element = self.tools.elements.get(action.ref, {})
        allowed = await self.approval(
            {
                "url": self.state["observation"]["url"],
                "label": element.get("label", "Control"),
                "form_submission": bool(element.get("submit")),
            }
        )
        await self.apply(action, approved=allowed, denied=not allowed)
        return self.snapshot()

    async def apply(self, action: Decision, approved: bool = False, denied: bool = False):
        page = self.state["observation"]["url"].rstrip("/")
        element = self.tools.elements.get(action.ref)
        destination = (
            action.value
            if action.tool == "navigate"
            else element["href"]
            if element and action.tool == "click_element"
            else ""
        )
        depth = self.state["discovered"].get(page, self.request.max_depth)
        known_depth = self.state["discovered"].get(destination.rstrip("/"), 999)
        rejected = (
            "Action approval declined"
            if denied
            else "Destination is unknown or exceeds exploration depth"
            if destination
            and (known_depth > self.request.max_depth or not self.scope.allows(destination))
            else "Exploration depth reached"
            if action.tool == "click_element"
            and not destination
            and depth >= self.request.max_depth
            else ""
        )
        navigation_link = None
        if action.tool == "navigate":
            links = [
                item
                for item in self.tools.elements.values()
                if item["role"] == "link"
                and item["visible"]
                and not item["disabled"]
                and item["href"].rstrip("/") == destination.rstrip("/")
            ]
            if len(links) == 1:
                navigation_link = links[0]
        since = self.tools.session.events
        if rejected:
            result = ToolResult(ok=False, duration_ms=0, error=rejected)
        else:
            result = await self.tools.run(action, approved=approved)
        self.state["step"] += 1
        detail = {
            "step": self.state["step"],
            "tool": action.tool,
            "label": element["label"] if element else "",
            "url": page,
            "duration_ms": result.duration_ms,
            "invalid_fields": result.data.get("invalid_fields_before_submit"),
            "decision": redact(action.reason, self.secrets, 180),
            "ok": result.ok,
            "error": result.error,
            "goal": self.goal().get("title", ""),
            "viewport": self.state["viewport"],
        }
        self.state["actions"] = [*self.state["actions"], detail]
        await self.emit("action", detail)
        if result.ok:
            if self.state["retries"]:
                self.recovered += 1
            self.state["retries"] = 0
            if action.tool in MUTATIONS:
                self.trace.append(
                    {
                        "tool": action.tool,
                        "element": element,
                        "navigation_link": navigation_link,
                        "value": action.value,
                        "approved": approved,
                    }
                )
            if destination:
                self.viewport_visited.add(destination.rstrip("/"))
            self.linked = bool(
                destination and destination.rstrip("/") != self.request.url.rstrip("/")
            )
        else:
            self.failed += 1
            self.state["retries"] += 1
        await self.observe(since, screenshot=result.ok)
        self.state["route"] = (
            "verify"
            if self.state["candidates"]
            else "plan"
            if self.state["retries"] >= 3 and self.replans < 2 and self.request.mode == "routed"
            else "execute"
        )
        if self.state["route"] == "plan":
            self.replans += 1

    async def observe(self, since: int, screenshot: bool):
        # Briefly allow fetch responses and UI updates to settle before collecting evidence.
        await asyncio.sleep(0.10)
        observation = await self.tools.observation()
        url = observation["url"].rstrip("/")
        found = dict(self.state["discovered"])
        previous_url = self.state["observation"].get("url", self.request.url).rstrip("/")
        depth = found.get(url, found.get(previous_url, 0) + 1)
        if self.scope.allows(url):
            found[url] = depth
            self.viewport_visited.add(url)
            for element in observation["elements"]:
                href = element["href"].rstrip("/")
                if href and self.scope.allows(href) and len(found) < 250:
                    found[href] = min(found.get(href, depth + 1), depth + 1)
        visited = sorted(set(self.state["visited"]) | self.viewport_visited)
        self.state.update(observation=observation, discovered=found, visited=visited)
        capture = (
            await self.tools.run(decision("capture_screenshot", "Capture visible browser state"))
            if screenshot
            else None
        )
        image = capture.data.get("screenshot") if capture else None
        await self.emit(
            "observation",
            {
                "url": observation["url"],
                "title": observation["title"],
                "screenshot": image,
                "viewport": self.state["viewport"],
                "discovered": list(found),
                "visited": visited,
                "goal": self.goal().get("title", ""),
            },
        )
        candidates = await inspect(self.tools.session, self.request, since, self.linked)
        await self.record_candidates(candidates, image)

    def inferred_candidate(self, concern: Concern, observation: dict) -> dict | None:
        actual = redact(concern.visible_evidence, self.secrets, 180)
        if not actual or actual not in observation["text"]:
            return None
        return {
            "code": "inferred",
            "category": "functional",
            "key": actual,
            "page": observation["url"],
            "expected": redact(concern.expected, self.secrets, 180),
            "actual": actual,
            "oracle": "",
        }

    async def record_candidates(self, candidates: list[dict], image: str | None):
        added: list[dict] = []
        for item in candidates:
            key = signature(item)
            stamp = (self.state["viewport"], key)
            if stamp in self.replayed:
                continue
            self.replayed.add(stamp)
            added.append(
                {
                    **item,
                    "signature": key,
                    "screenshot": image,
                    "console": list(self.tools.session.console)[-8:],
                    "network": list(self.tools.session.network)[-8:],
                }
            )
            await self.emit(
                "candidate",
                {
                    "signature": key,
                    "category": item["category"],
                    "page": item["page"],
                    "actual": item["actual"],
                },
            )
        self.state["candidates"] = [*self.state["candidates"], *added]

    async def verifier(self, state: AgentState) -> AgentState:
        self.state.update(state)
        if not self.state["candidates"]:
            return self.snapshot()
        replay_enabled = self.request.mode == "routed" or self.settings.demo_only
        reproduced, attempt, evidence = (
            await self.reproduce()
            if replay_enabled
            else (
                set(),
                "isolated replay disabled for this baseline",
                None,
            )
        )
        blocked_goal = False
        for candidate in self.state["candidates"]:
            key = candidate["signature"]
            matched = key in reproduced
            assessment = "supported"
            definite_missing_link = (
                matched
                and candidate["oracle"] == "advertised link"
                and candidate.get("status") in {404, 410}
            )
            blocked_goal = blocked_goal or definite_missing_link
            if (
                self.request.mode == "routed"
                and not self.model_problem
                and not definite_missing_link
            ):
                try:
                    review = await self.provider.ask(
                        Review,
                        "Assess the product QA claim using observed evidence and oracle. "
                        "A supplied oracle is an independent expectation. A linked page returning "
                        "a reproducible HTTP 404 supports a navigation defect. An unlinked "
                        "page or a repeated observation without an oracle is insufficient.",
                        {
                            "finding": {k: v for k, v in candidate.items() if k != "screenshot"},
                            "reproduced": matched,
                            "objective": self.state["objective"],
                        },
                        reason="verification",
                    )
                    assessment = review.assessment
                except ModelUnavailable:
                    assessment = "uncertain"
            valid = bool(candidate["oracle"])
            if assessment == "unsupported":
                status = "rejected"
            elif matched and valid and assessment == "supported":
                status = "confirmed"
            elif not valid:
                status = "suspected"
            else:
                status = "inconclusive"
            result = {
                **candidate,
                "id": str(uuid4()),
                "title": {
                    "navigation": "Advertised page failed to load",
                    "runtime": "Uncaught browser error",
                    "api": "Application request returned a server error",
                    "image": "Visible image failed to load",
                    "contract": "Application output differs from the supplied expectation",
                    "overflow": "Horizontal page overflow",
                    "overlap": "Overlapping controls",
                    "clipping": "Clipped controls",
                    "bounds": "Controls outside viewport width",
                    "inferred": "Possible functional mismatch",
                }[candidate["code"]],
                "description": candidate["actual"],
                "status": status,
                "severity": "high" if candidate["code"] in {"runtime", "api"} else "medium",
                "confidence": 0.95 if status == "confirmed" else 0.55 if valid else 0.35,
                "steps": [
                    f"Open {self.request.url}",
                    *[
                        f"{item['tool']}: {item['element']['label'] if item['element'] else item['value']}"
                        for item in self.trace
                    ],
                ],
                "browser": "Chromium",
                "viewport": self.state["viewport"],
                "dimensions": self.dimensions(),
                "timestamp": datetime.now(UTC).isoformat(),
                "attempts": [
                    {
                        "result": "reproduced" if matched else attempt,
                        "attempted": replay_enabled
                        and not attempt.startswith("replay unavailable"),
                        "screenshot": evidence if matched else None,
                    }
                ],
            }
            previous = next(
                (item for item in self.state["findings"] if item["signature"] == key), None
            )
            rank = {"confirmed": 3, "suspected": 2, "inconclusive": 1, "rejected": 0}
            if previous and rank[previous["status"]] >= rank[status]:
                continue
            result["id"] = previous["id"] if previous else result["id"]
            if status == "confirmed":
                source = generate(candidate, self.request.url, self.trace, self.dimensions())
                if source:
                    result["regression"] = {"source": source, "validation": "syntax validated"}
            self.state["findings"] = [
                *(item for item in self.state["findings"] if item["signature"] != key),
                result,
            ]
            await self.emit("finding", result)
        self.state.update(candidates=[], route="execute")
        if blocked_goal and self.state["objective"] and self.goal():
            # The failed navigation answered this scenario and blocks work beyond the link.
            return await self.complete()
        return self.snapshot()

    async def reproduce(self) -> tuple[set, str, str | None]:
        if (
            any(
                item["approved"] or item["value"] in {"test-user", "test-password"}
                for item in self.trace
            )
            or len(self.trace) > 10
            or self.state["replay_steps"] + len(self.trace) + 1 > self.request.max_steps
        ):
            return set(), "replay unavailable within permitted budget", None
        self.state["replay_steps"] += len(self.trace) + 1
        async with isolated(self.browser, self.scope, self.dimensions(), self.secrets) as session:
            tools = BrowserTools(session, self.artifacts, self.request.credentials)
            if not (
                await tools.run(decision("navigate", "Open fresh browser", value=self.request.url))
            ).ok:
                return set(), "fresh navigation failed", None
            for item in self.trace:
                ref = ""
                if item["element"]:
                    await tools.observation()
                    matches = [
                        key
                        for key, element in tools.elements.items()
                        if identity(element) == identity(item["element"])
                    ]
                    if len(matches) != 1:
                        return set(), "control could not be located uniquely", None
                    ref = matches[0]
                result = await tools.run(
                    decision(item["tool"], "Replay recorded action", ref, item["value"])
                )
                if not result.ok:
                    return set(), "a recorded action failed in the fresh context", None
            await asyncio.sleep(0.15)
            reproduced = await inspect(session, self.request, 0, self.linked)
            observation = await tools.observation()
            for item in self.state["candidates"]:
                if (
                    item["code"] == "inferred"
                    and item["page"] == observation["url"]
                    and item["actual"] in observation["text"]
                ):
                    reproduced.append(item)
            screenshot = await tools.run(decision("capture_screenshot", "Capture replay evidence"))
            return (
                {signature(item) for item in reproduced},
                "signature did not recur",
                screenshot.data.get("screenshot"),
            )

    async def reporter(self, state: AgentState) -> AgentState:
        self.state.update(state)
        if self.request.mode == "routed" and not self.model_problem:
            try:
                summary = await self.provider.ask(
                    Summary,
                    "Summarize testing activity in one sentence. Use only supplied facts.",
                    self.report()["coverage"],
                    reason="summary",
                )
                self.summary = redact(summary.summary, self.secrets, 180)
            except ModelUnavailable:
                pass
        return self.snapshot()

    def snapshot(self) -> AgentState:
        self.state["usage"] = {
            "requests": getattr(self.provider, "requests", 0),
            "budgeted_requests": getattr(self.provider, "budgeted_requests", 0),
            "throttled_requests": getattr(self.provider, "throttled_requests", 0),
            "budgeted_tokens": getattr(self.provider, "tokens", 0),
            "errors": getattr(self.provider, "errors", 0),
        }
        return dict(self.state)

    def report(self) -> dict:
        state = self.state
        scenarios = list(state["scenarios"])
        seen = {(item["viewport"], item["title"]) for item in scenarios}
        for goal in state["plan"]:
            title = goal["title"]
            stamp = (state.get("viewport", ""), title)
            if stamp not in seen:
                scenarios.append({"viewport": stamp[0], "title": title, "status": "incomplete"})
        completed = sum(item["status"] == "completed" for item in scenarios)
        attempted = {(item["viewport"], item["goal"]) for item in state["actions"] if item["goal"]}
        return {
            "model_usage": self.snapshot()["usage"],
            "run_id": self.run_id,
            "status": state["status"],
            "reason": state["stop_reason"],
            "summary": self.summary,
            "mode": self.request.mode,
            "findings": state["findings"],
            "duration_ms": round((monotonic() - self.start) * 1000),
            "coverage": {
                "discovered": sorted(state["discovered"]),
                "visited": state["visited"],
                "scenarios": scenarios,
                "completed": completed,
                "attempted": len(attempted),
                "steps": state["step"],
                "failed_actions": self.failed,
                "recoveries": self.recovered,
                "replay_steps": state["replay_steps"],
            },
        }
