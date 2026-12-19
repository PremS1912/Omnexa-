"""Isolated browser runner — executed ONLY as a separate process.

    python -m omnexa.domains.browser.runner

Protocol: newline-delimited JSON on stdin/stdout.
Requests:  {"op": "open", "session_id": ..., "allowed_hosts": [...]}
           {"op": "action", "action_type": ..., "arguments": {...}}
           {"op": "close"}
Responses: {"ok": true, "result": {...}} | {"ok": false, "code": ..., "message": ...}

One runner process serves exactly one browser session with an ephemeral
profile (no persistent storage, no host mounts). Playwright is imported
lazily here and nowhere else; if it (or Chromium) is not installed in the
runner environment, ``open`` fails with ``browser.driver_unavailable`` —
an explicit gated error, never a fake success. Set
``OMNEXA_BROWSER_RUNNER_DRIVER=fake`` only for deterministic protocol
tests in non-production environments.
"""

from __future__ import annotations

import base64
import hashlib
import importlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_MAX_EXTRACT_CHARS = int(os.environ.get("BROWSER_MAX_EXTRACT_CHARS", "20000"))
_ACTION_TIMEOUT_MS = int(float(os.environ.get("BROWSER_ACTION_TIMEOUT_SECONDS", "30")) * 1000)
_MAX_DOWNLOAD_BYTES = int(os.environ.get("BROWSER_MAX_DOWNLOAD_BYTES", str(10 * 1024 * 1024)))
_MAX_SCREENSHOT_BYTES = int(os.environ.get("BROWSER_MAX_SCREENSHOT_BYTES", str(1024 * 1024)))


class RunnerError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def load_playwright() -> Any:
    """Import Playwright lazily; missing package/browser is a gated error."""
    try:
        module = importlib.import_module("playwright.sync_api")
    except ImportError as exc:
        raise RunnerError(
            "browser.driver_unavailable",
            "Playwright is not installed in the browser runner environment. "
            "Install the optional 'playwright' package and Chromium in the "
            "runner image; the API process never runs a browser.",
        ) from exc
    return module


def _host_allowed(host: str | None, allowed_hosts: list[str]) -> bool:
    if not host:
        return False
    host = host.lower().rstrip(".")
    for pattern in allowed_hosts:
        pattern = pattern.lower()
        if pattern.startswith("*."):
            bare = pattern[2:]
            if host == bare or host.endswith("." + bare):
                return True
        elif host == pattern:
            return True
    return False


class PlaywrightSession:
    """One Chromium browser + ephemeral context + page (runner process only)."""

    def __init__(self, allowed_hosts: list[str]) -> None:
        self.allowed_hosts = allowed_hosts
        sync_api = load_playwright()
        self._playwright = sync_api.sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch(headless=True)
        except Exception as exc:
            self._playwright.stop()
            raise RunnerError(
                "browser.driver_unavailable",
                "Chromium could not be launched in the browser runner environment.",
            ) from exc
        # Ephemeral profile: fresh context, downloads captured to a temp dir
        # that is deleted with the process; nothing persists across sessions.
        self._context = self._browser.new_context(accept_downloads=True)
        self._context.set_default_timeout(_ACTION_TIMEOUT_MS)
        self._page = self._context.new_page()
        self._page.route("**/*", self._guard_request)

    def _guard_request(self, route: Any) -> None:
        """Abort any request outside the allowlist (defense in depth vs SSRF)."""
        parsed = urlparse(route.request.url)
        if parsed.scheme in {"http", "https"} and _host_allowed(
            parsed.hostname, self.allowed_hosts
        ):
            route.continue_()
        elif parsed.scheme in {"about", "data", "blob"}:
            route.continue_()
        else:
            route.abort("blockedbyclient")

    def perform(self, action_type: str, arguments: dict[str, Any]) -> dict[str, Any]:
        page = self._page
        try:
            if action_type == "navigate":
                url = str(arguments["url"])
                if not _host_allowed(urlparse(url).hostname, self.allowed_hosts):
                    raise RunnerError("browser.url_blocked", "Host is not allowlisted")
                page.goto(url, wait_until="domcontentloaded", timeout=_ACTION_TIMEOUT_MS)
                return {"url": page.url, "title": page.title()}
            if action_type == "extract_text":
                text = page.inner_text("body")[:_MAX_EXTRACT_CHARS]
                return {"url": page.url, "text": text}
            if action_type == "screenshot":
                # Bound the capture itself: clip to a fixed viewport
                # region and use JPEG quality so the payload is capped
                # at capture time, not only trimmed afterwards.
                viewport = page.viewport_size or {"width": 1280, "height": 720}
                clip = {
                    "x": 0,
                    "y": 0,
                    "width": min(int(viewport["width"]), 1920),
                    "height": min(int(viewport["height"]), 1080),
                }
                png = page.screenshot(type="jpeg", quality=70, clip=clip)
                if len(png) > _MAX_SCREENSHOT_BYTES:
                    return {
                        "url": page.url,
                        "screenshot_b64": None,
                        "screenshot_bytes": len(png),
                        "screenshot_truncated": True,
                        "screenshot_sha256": hashlib.sha256(png).hexdigest(),
                    }
                return {
                    "url": page.url,
                    "screenshot_b64": base64.b64encode(png).decode("ascii"),
                    "screenshot_bytes": len(png),
                    "screenshot_sha256": hashlib.sha256(png).hexdigest(),
                }
            if action_type == "click":
                page.click(str(arguments["selector"]), timeout=_ACTION_TIMEOUT_MS)
                return {"url": page.url, "selector": arguments["selector"]}
            if action_type == "type":
                page.fill(
                    str(arguments["selector"]),
                    str(arguments["text"]),
                    timeout=_ACTION_TIMEOUT_MS,
                )
                return {
                    "url": page.url,
                    "selector": arguments["selector"],
                    "text_length": len(str(arguments["text"])),
                }
            if action_type == "submit":
                page.click(str(arguments["selector"]), timeout=_ACTION_TIMEOUT_MS)
                page.wait_for_load_state("domcontentloaded", timeout=_ACTION_TIMEOUT_MS)
                return {"url": page.url, "selector": arguments["selector"]}
            if action_type == "download":
                with page.expect_download(timeout=_ACTION_TIMEOUT_MS) as download_info:
                    page.click(str(arguments["selector"]), timeout=_ACTION_TIMEOUT_MS)
                download = download_info.value
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / "download.bin"
                    download.save_as(str(target))
                    # Stat first and read only the capped prefix; never
                    # load an unbounded download into memory.
                    size = target.stat().st_size
                    with target.open("rb") as handle:
                        payload = handle.read(_MAX_DOWNLOAD_BYTES)
                    truncated = size > _MAX_DOWNLOAD_BYTES
                return {
                    "url": page.url,
                    "filename": Path(str(download.suggested_filename)).name,
                    "size_bytes": len(payload),
                    "total_size_bytes": size,
                    "truncated": truncated,
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
        except RunnerError:
            raise
        except Exception as exc:
            raise RunnerError(
                "browser.driver_error", f"Browser action failed: {type(exc).__name__}"
            ) from exc
        raise RunnerError("browser.validation_failed", f"Unknown action: {action_type}")

    def close(self) -> None:
        for resource in (self._context, self._browser):
            try:
                resource.close()
            except Exception:
                pass
        try:
            self._playwright.stop()
        except Exception:
            pass


class FakeSession:
    """Deterministic session for runner protocol tests (explicit opt-in only)."""

    def __init__(self, allowed_hosts: list[str]) -> None:
        from omnexa.domains.browser.driver import FakeBrowserDriver

        self._driver = FakeBrowserDriver()
        self._allowed_hosts = allowed_hosts
        self._session_id = "runner-fake"
        import asyncio

        asyncio.run(self._driver.open_session(self._session_id, allowed_hosts))

    def perform(self, action_type: str, arguments: dict[str, Any]) -> dict[str, Any]:
        import asyncio

        return asyncio.run(self._driver.perform(self._session_id, action_type, arguments))

    def close(self) -> None:
        pass


def _make_session(allowed_hosts: list[str]) -> Any:
    if os.environ.get("OMNEXA_BROWSER_RUNNER_DRIVER", "playwright") == "fake":
        return FakeSession(allowed_hosts)
    return PlaywrightSession(allowed_hosts)


def handle(request: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    """Handle one protocol request; ``state`` holds the single session."""
    op = request.get("op")
    try:
        if op == "open":
            if state.get("session") is not None:
                raise RunnerError("browser.driver_error", "Runner already serves a session")
            allowed = [str(host) for host in request.get("allowed_hosts", [])]
            state["session"] = _make_session(allowed)
            return {"ok": True, "result": {"session_id": request.get("session_id")}}
        if op == "action":
            session = state.get("session")
            if session is None:
                raise RunnerError("browser.driver_error", "No browser session is open")
            result = session.perform(
                str(request.get("action_type")), dict(request.get("arguments", {}))
            )
            return {"ok": True, "result": result}
        if op == "close":
            session = state.pop("session", None)
            if session is not None:
                session.close()
            return {"ok": True, "result": {"closed": True}}
        raise RunnerError("browser.validation_failed", f"Unknown runner op: {op}")
    except RunnerError as exc:
        return {"ok": False, "code": exc.code, "message": exc.message}


def main() -> None:
    state: dict[str, Any] = {}
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        request: dict[str, Any] = {}
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            response: dict[str, Any] = {
                "ok": False,
                "code": "browser.validation_failed",
                "message": "Runner request is not valid JSON",
            }
        else:
            response = handle(request, state)
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()
        if request.get("op") == "close" and response.get("ok"):
            break


if __name__ == "__main__":
    main()
