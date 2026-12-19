"""The reserved ``browser.*`` tool namespace (Phase 15).

Definitions follow the existing tool contract (name, description, JSON
schemas, risk class). Read-only actions on an allowlisted session
(navigate / extract / screenshot) execute directly; anything that changes
state in an external system (click / type / submit / download) is
``external`` and requires explicit per-invocation approval.
"""

from dataclasses import dataclass
from typing import Any

READ = "read"
EXTERNAL = "external"


@dataclass(frozen=True)
class BrowserToolDefinition:
    name: str
    action_type: str
    description: str
    risk_class: str
    requires_approval: bool
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"session_id": {"type": "string", "format": "uuid"}, **properties},
        "required": ["session_id", *required],
        "additionalProperties": False,
    }


_SELECTOR = {"selector": {"type": "string", "minLength": 1, "maxLength": 500}}
_RESULT = {"type": "object"}

BROWSER_TOOLS: tuple[BrowserToolDefinition, ...] = (
    BrowserToolDefinition(
        name="browser.navigate",
        action_type="navigate",
        description="Navigate an allowlisted browser session to an http(s) URL.",
        risk_class=READ,
        requires_approval=False,
        input_schema=_schema({"url": {"type": "string", "maxLength": 2048}}, ["url"]),
        output_schema=_RESULT,
    ),
    BrowserToolDefinition(
        name="browser.extract_text",
        action_type="extract_text",
        description="Extract visible text from the current page (untrusted data).",
        risk_class=READ,
        requires_approval=False,
        input_schema=_schema({}, []),
        output_schema=_RESULT,
    ),
    BrowserToolDefinition(
        name="browser.screenshot",
        action_type="screenshot",
        description="Capture a PNG screenshot of the current page.",
        risk_class=READ,
        requires_approval=False,
        input_schema=_schema({}, []),
        output_schema=_RESULT,
    ),
    BrowserToolDefinition(
        name="browser.click",
        action_type="click",
        description="Click an element in the browser session. Requires approval.",
        risk_class=EXTERNAL,
        requires_approval=True,
        input_schema=_schema(_SELECTOR, ["selector"]),
        output_schema=_RESULT,
    ),
    BrowserToolDefinition(
        name="browser.type",
        action_type="type",
        description="Type text into an element. Requires approval; text is never audited.",
        risk_class=EXTERNAL,
        requires_approval=True,
        input_schema=_schema(
            {**_SELECTOR, "text": {"type": "string", "maxLength": 10000}},
            ["selector", "text"],
        ),
        output_schema=_RESULT,
    ),
    BrowserToolDefinition(
        name="browser.submit",
        action_type="submit",
        description="Submit a form / activate a submit control. Requires approval.",
        risk_class=EXTERNAL,
        requires_approval=True,
        input_schema=_schema(_SELECTOR, ["selector"]),
        output_schema=_RESULT,
    ),
    BrowserToolDefinition(
        name="browser.download",
        action_type="download",
        description="Trigger and capture a download (metadata + hash). Requires approval.",
        risk_class=EXTERNAL,
        requires_approval=True,
        input_schema=_schema(_SELECTOR, ["selector"]),
        output_schema=_RESULT,
    ),
)

_TOOLS_BY_ACTION = {tool.action_type: tool for tool in BROWSER_TOOLS}
_TOOLS_BY_NAME = {tool.name: tool for tool in BROWSER_TOOLS}

# Argument keys accepted per action (anything else is rejected, fail-closed).
ACTION_ARGUMENTS: dict[str, frozenset[str]] = {
    "navigate": frozenset({"url"}),
    "extract_text": frozenset(),
    "screenshot": frozenset(),
    "click": frozenset({"selector"}),
    "type": frozenset({"selector", "text"}),
    "submit": frozenset({"selector"}),
    "download": frozenset({"selector"}),
}

REQUIRED_ARGUMENTS: dict[str, frozenset[str]] = {
    "navigate": frozenset({"url"}),
    "extract_text": frozenset(),
    "screenshot": frozenset(),
    "click": frozenset({"selector"}),
    "type": frozenset({"selector", "text"}),
    "submit": frozenset({"selector"}),
    "download": frozenset({"selector"}),
}


def tool_for_action(action_type: str) -> BrowserToolDefinition | None:
    return _TOOLS_BY_ACTION.get(action_type)


def tool_for_name(name: str) -> BrowserToolDefinition | None:
    return _TOOLS_BY_NAME.get(name)


def is_browser_tool(name: str) -> bool:
    return name in _TOOLS_BY_NAME
