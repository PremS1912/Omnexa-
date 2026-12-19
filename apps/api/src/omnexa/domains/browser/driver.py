"""Browser driver abstraction (Phase 15, ADR-0013 / ADR-0022).

No browser ever runs in the API process. The production driver
(:class:`~omnexa.domains.browser.subprocess_driver.SubprocessBrowserDriver`)
talks to an isolated runner subprocess; Playwright/Chromium are imported
only inside that runner. ``FakeBrowserDriver`` is deterministic and for
tests / explicit non-production opt-in only — it is never selected by
default, and selecting it in production is a gated error.
"""

from __future__ import annotations

import base64
import hashlib
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import urlparse

from omnexa.domains.browser.exceptions import BrowserDisabled, BrowserDriverError

# 1x1 transparent PNG, returned by the fake driver for screenshot actions.
_FAKE_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


class BrowserDriver(ABC):
    """Interface between the API-side service and an isolated browser runtime."""

    name: str = "abstract"

    @abstractmethod
    async def open_session(self, session_id: str, allowed_hosts: list[str]) -> dict[str, Any]:
        """Start an isolated browser session. Raises BrowserError on failure."""
        ...

    @abstractmethod
    async def perform(
        self, session_id: str, action_type: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        """Perform one already-validated, already-approved action."""
        ...

    @abstractmethod
    async def close_session(self, session_id: str) -> None:
        """Destroy the session and its ephemeral profile."""
        ...


class DisabledBrowserDriver(BrowserDriver):
    """Explicit gated error when browser automation is not enabled."""

    name = "disabled"

    async def open_session(self, session_id: str, allowed_hosts: list[str]) -> dict[str, Any]:
        raise BrowserDisabled()

    async def perform(
        self, session_id: str, action_type: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        raise BrowserDisabled()

    async def close_session(self, session_id: str) -> None:
        raise BrowserDisabled()


class FakeBrowserDriver(BrowserDriver):
    """Deterministic in-memory driver for tests. Never a production path."""

    name = "fake"

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.performed: list[tuple[str, str, dict[str, Any]]] = []

    async def open_session(self, session_id: str, allowed_hosts: list[str]) -> dict[str, Any]:
        self.sessions[session_id] = {"allowed_hosts": list(allowed_hosts), "current_url": None}
        return {"session_id": session_id, "driver": self.name}

    async def perform(
        self, session_id: str, action_type: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        session = self.sessions.get(session_id)
        if session is None:
            raise BrowserDriverError(message="Fake browser session is not open")
        self.performed.append((session_id, action_type, dict(arguments)))
        if action_type == "navigate":
            url = str(arguments["url"])
            session["current_url"] = url
            return {"url": url, "title": f"Fake page: {urlparse(url).hostname}"}
        if action_type == "extract_text":
            return {
                "url": session["current_url"],
                "text": f"Fake extracted text from {session['current_url']}",
            }
        if action_type == "screenshot":
            return {
                "url": session["current_url"],
                "screenshot_b64": base64.b64encode(_FAKE_PNG).decode("ascii"),
                "screenshot_bytes": len(_FAKE_PNG),
                "screenshot_sha256": hashlib.sha256(_FAKE_PNG).hexdigest(),
            }
        if action_type in {"click", "submit"}:
            return {"url": session["current_url"], "selector": arguments.get("selector")}
        if action_type == "type":
            # Never echo typed text back.
            return {
                "url": session["current_url"],
                "selector": arguments.get("selector"),
                "text_length": len(str(arguments.get("text", ""))),
            }
        if action_type == "download":
            payload = b"fake-download"
            return {
                "url": session["current_url"],
                "filename": "fake-download.bin",
                "size_bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        raise BrowserDriverError(message=f"Unknown browser action: {action_type}")

    async def close_session(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)
