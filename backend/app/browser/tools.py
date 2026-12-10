"""Browser callable surface and stale-reference recovery."""

import re
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urljoin
from uuid import uuid4

from playwright.async_api import Error
from pydantic import Field, ValidationError

from ..schemas import Credentials, Decision, StrictModel, ToolResult
from ..security import CONSEQUENTIAL, ScopeError, origin, parse_url, public_url
from .checks import layout
from .manager import BrowserSession
from .observer import identity, observe

FIXTURES = {
    "name": "Jamie Sample",
    "email": "qa@example.test",
    "search": "notebook",
    "invalid-email": "not-an-email",
    "empty": "",
    "number": "2",
    "invalid-user": "invalid@example.test",
    "invalid-password": "fictional-invalid",
}


class Destination(StrictModel):
    value: str = Field(min_length=1, max_length=500)


class ElementRef(StrictModel):
    ref: str = Field(pattern=r"^e\d+-\d+$")


class Input(ElementRef):
    value: Literal[
        "name",
        "email",
        "search",
        "invalid-email",
        "empty",
        "number",
        "test-user",
        "test-password",
        "invalid-user",
        "invalid-password",
    ]


class Selection(ElementRef):
    value: str = Field(min_length=1, max_length=80)


class Key(ElementRef):
    value: Literal["Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]


class Scroll(StrictModel):
    value: Literal["up", "down"]


SCHEMAS = {
    "navigate": Destination,
    "click_element": ElementRef,
    "fill_input": Input,
    "select_option": Selection,
    "press_key": Key,
    "scroll_page": Scroll,
    "wait_for_element": ElementRef,
    "check_element_visibility": ElementRef,
    **dict.fromkeys(
        (
            "observe_page",
            "go_back",
            "capture_screenshot",
            "get_console_errors",
            "get_network_errors",
            "check_page_layout",
        ),
        StrictModel,
    ),
}


class BrowserTools:
    def __init__(
        self,
        session: BrowserSession,
        artifacts: Path,
        credentials: Credentials | None = None,
    ):
        self.session = session
        self.page = session.page
        self.artifacts = artifacts
        self.credentials = credentials
        self.revision = 0
        self.elements: dict[str, dict] = {}

    async def observation(self) -> dict:
        self.revision += 1
        observation, self.elements = await observe(self.page, self.revision, self.session.secrets)
        return observation

    async def locate(self, ref: str):
        element = self.elements.get(ref)
        if not element:
            raise ScopeError("Element reference is stale. Observe the page again.")
        _, current = await observe(self.page, self.revision, self.session.secrets)
        if ref not in current or identity(current[ref]) != identity(element):
            raise ScopeError("Element changed. Observe the page again.")
        if any(current[ref][field] != element[field] for field in ("form_action", "form_method")):
            raise ScopeError("Element changed. Observe the page again.")
        locator = self.page.locator(element["selector"])
        return locator, element

    async def needs_approval(self, action: Decision) -> bool:
        if action.tool != "click_element":
            return False
        _, element = await self.locate(action.ref)
        return bool(
            element["submit"]
            or CONSEQUENTIAL.search(
                " ".join((element["label"], element["href"], element["name"], element["id"]))
            )
        )

    def _fill_value(self, fixture: str, element: dict) -> str:
        if fixture in {"test-user", "test-password"}:
            if not self.credentials:
                raise ScopeError("No sandbox credentials supplied")
            target = urljoin(self.page.url, element["form_action"])
            if (
                element["form_method"].lower() != "post"
                or not self.session.scope.allows(target)
                or origin(parse_url(target)) != origin(parse_url(self.page.url))
            ):
                raise ScopeError("Sandbox credentials require a same-origin POST form")
            is_password = element["type"] == "password"
            if fixture == "test-password" and is_password:
                return self.credentials.password.get_secret_value()
            user_label = " ".join((element["label"], element["name"], element["id"]))
            if (
                fixture == "test-user"
                and not is_password
                and (element["type"] == "email" or re.search(r"user|email|login", user_label, re.I))
            ):
                return self.credentials.username.get_secret_value()
            raise ScopeError("Credential fixture does not match the field")
        return FIXTURES[fixture]

    async def run(self, action: Decision, *, approved: bool = False) -> ToolResult:
        started = monotonic()
        try:
            self.session.redirect_hops = 0
            self.session.redirects.clear()
            data = await self._execute(action, approved)
            await self.session.settle()
            return ToolResult(ok=True, duration_ms=round((monotonic() - started) * 1000), data=data)
        except (KeyError, ScopeError, Error, ValidationError) as exc:
            if isinstance(exc, ScopeError):
                message = str(exc)
            elif isinstance(exc, (ValidationError, KeyError)):
                message = "Tool arguments did not pass validation"
            else:
                message = "Browser action failed or timed out"
            return ToolResult(
                ok=False,
                duration_ms=round((monotonic() - started) * 1000),
                error=message,
            )

    async def _execute(self, action: Decision, approved: bool) -> dict:
        schema = SCHEMAS[action.tool]
        args = schema.model_validate({key: getattr(action, key) for key in schema.model_fields})
        tool = action.tool
        if isinstance(args, ElementRef):
            locator, element = await self.locate(args.ref)
            if tool == "click_element":
                if await self.needs_approval(action) and not approved:
                    raise ScopeError("Human approval required")
                if element["href"] and not self.session.scope.allows(element["href"]):
                    raise ScopeError("Link is outside the approved scope")
                target = urljoin(self.page.url, element["form_action"])
                submit = element["submit"]
                if submit and not self.session.scope.allows(target):
                    raise ScopeError("Form destination is outside the approved scope")
                invalid_fields = (
                    await locator.evaluate(
                        "el => Array.from(el.form.elements).filter(field => "
                        "field.willValidate && !field.validity.valid).length"
                    )
                    if submit
                    else 0
                )
                if approved and submit and element["form_method"].lower() == "post":
                    self.session.write_target = public_url(target)
                try:
                    await locator.click()
                finally:
                    self.session.write_target = None
                if submit:
                    return {"invalid_fields_before_submit": invalid_fields}
            elif isinstance(args, Input):
                if args.value in {"invalid-user", "invalid-password", "test-user", "test-password"}:
                    self.session.sensitive = True
                await locator.fill(self._fill_value(args.value, element))
            elif isinstance(args, Selection):
                await locator.select_option(label=args.value)
            elif isinstance(args, Key):
                await locator.press(args.value)
            elif tool == "wait_for_element":
                await locator.wait_for(state="visible")
            elif tool == "check_element_visibility":
                return {"visible": await locator.is_visible()}
        elif isinstance(args, Destination):
            if not self.session.scope.allows(args.value):
                raise ScopeError("Navigation is outside the approved scope")
            await self.page.goto(args.value, wait_until="domcontentloaded")
        elif isinstance(args, Scroll):
            await self.page.mouse.wheel(0, 560 if args.value == "down" else -560)
        elif tool == "go_back":
            await self.page.go_back(wait_until="domcontentloaded")
        elif tool == "observe_page":
            return await self.observation()
        elif tool == "capture_screenshot":
            if self.credentials or self.session.sensitive:
                return {"suppressed": True}
            self.artifacts.mkdir(parents=True, exist_ok=True)
            name = f"{uuid4()}.png"
            await self.page.screenshot(
                path=self.artifacts / name,
                timeout=3000,
                animations="disabled",
                mask=[self.page.locator("input,textarea,[contenteditable]")],
            )
            return {"screenshot": name}
        elif tool == "check_page_layout":
            return await layout(self.page)
        elif tool == "get_console_errors":
            return {"events": list(self.session.console)}
        elif tool == "get_network_errors":
            return {"events": list(self.session.network)}
        return {}
