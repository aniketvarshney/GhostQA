from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

Category = Literal["functional", "authentication", "errors", "responsive", "exploratory"]
Mode = Literal["deterministic", "single", "routed"]
Viewport = Literal["desktop", "tablet", "mobile"]
VIEWPORTS = {"desktop": (1440, 900), "tablet": (768, 1024), "mobile": (390, 844)}
Outcome = Literal["confirmed", "suspected", "inconclusive", "rejected"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(StrictModel):
    username: SecretStr
    password: SecretStr


class Contract(StrictModel):
    """A user-supplied assertion for a specific page and visible test ID."""

    path: str = Field(pattern=r"^/[a-zA-Z0-9/_-]*$", max_length=120)
    test_id: str = Field(pattern=r"^[\w-]+$", max_length=80)
    expected_text: Short


class Dimensions(StrictModel):
    width: int = Field(ge=240, le=2560)
    height: int = Field(ge=240, le=1800)


class RunRequest(StrictModel):
    url: str = Field(max_length=500)
    objective: str = Field(default="", max_length=1600)
    authorized: Literal[True]
    scope: list[Short] = Field(default_factory=list, max_length=8)
    categories: list[Category] = Field(
        default_factory=lambda: ["functional", "errors", "responsive", "exploratory"],
        min_length=1,
        max_length=5,
    )
    viewports: list[Viewport] = Field(
        default_factory=lambda: ["desktop"], min_length=1, max_length=3
    )
    viewport_sizes: dict[Viewport, Dimensions] = Field(default_factory=dict, max_length=3)
    max_steps: int = Field(18, ge=1, le=80)
    max_seconds: int = Field(100, ge=10, le=600)
    max_depth: int = Field(3, ge=0, le=8)
    mode: Mode = "routed"
    credentials: Credentials | None = Field(default=None, exclude=True)
    contracts: list[Contract] = Field(default_factory=list, max_length=20)


class Goal(StrictModel):
    title: Short
    criterion: Short


class Plan(StrictModel):
    goals: list[Goal] = Field(min_length=1, max_length=6)


class Concern(StrictModel):
    expected: Short
    visible_evidence: Short


class Decision(StrictModel):
    tool: Literal[
        "navigate",
        "observe_page",
        "click_element",
        "fill_input",
        "select_option",
        "press_key",
        "scroll_page",
        "go_back",
        "wait_for_element",
        "capture_screenshot",
        "get_console_errors",
        "get_network_errors",
        "check_element_visibility",
        "check_page_layout",
        "complete",
        "replan",
    ]
    ref: str = Field(default="", max_length=28)
    value: str = Field(default="", max_length=500)
    reason: Short
    concern: Concern | None = None


class Review(StrictModel):
    assessment: Literal["supported", "uncertain", "unsupported"]


class Summary(StrictModel):
    summary: Short


class ToolResult(StrictModel):
    ok: bool
    duration_ms: int
    error: str | None = None
    data: dict = Field(default_factory=dict)
