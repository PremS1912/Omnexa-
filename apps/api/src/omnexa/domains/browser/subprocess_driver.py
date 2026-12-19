"""Subprocess browser driver: the API-side half of the isolation boundary.

Spawns one isolated runner process per session
(``python -m omnexa.domains.browser.runner``) and speaks newline-delimited
JSON to it. The runner environment is scrubbed — no API secrets, database
URLs or provider keys cross the boundary; only PATH and browser limits.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from omnexa.core.config import Settings
from omnexa.domains.browser.driver import BrowserDriver
from omnexa.domains.browser.exceptions import (
    BrowserDriverError,
    BrowserDriverUnavailable,
    BrowserError,
    BrowserTimeout,
    BrowserUrlBlocked,
    BrowserValidationFailed,
)

_ERROR_TYPES: dict[str, type[BrowserError]] = {
    "browser.driver_unavailable": BrowserDriverUnavailable,
    "browser.url_blocked": BrowserUrlBlocked,
    "browser.validation_failed": BrowserValidationFailed,
    "browser.timeout": BrowserTimeout,
}


class _RunnerHandle:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self.lock = asyncio.Lock()


class SubprocessBrowserDriver(BrowserDriver):
    name = "playwright"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._handles: dict[str, _RunnerHandle] = {}

    def _runner_env(self) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONNOUSERSITE": "1",
            "BROWSER_ACTION_TIMEOUT_SECONDS": str(self._settings.browser_action_timeout_seconds),
            "BROWSER_MAX_EXTRACT_CHARS": str(self._settings.browser_max_extract_chars),
        }
        if self._settings.browser_driver == "fake":
            # Deterministic protocol tests only; gated to non-production in deps.
            env["OMNEXA_BROWSER_RUNNER_DRIVER"] = "fake"
        # Preserve PYTHONPATH so the runner can import omnexa in dev layouts.
        if os.environ.get("PYTHONPATH"):
            env["PYTHONPATH"] = os.environ["PYTHONPATH"]
        return env

    async def open_session(self, session_id: str, allowed_hosts: list[str]) -> dict[str, Any]:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "omnexa.domains.browser.runner",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=self._runner_env(),
        )
        handle = _RunnerHandle(process)
        self._handles[session_id] = handle
        try:
            return await self._request(
                handle,
                {"op": "open", "session_id": session_id, "allowed_hosts": allowed_hosts},
            )
        except Exception:
            self._handles.pop(session_id, None)
            await self._terminate(handle)
            raise

    async def perform(
        self, session_id: str, action_type: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        handle = self._handles.get(session_id)
        if handle is None:
            raise BrowserDriverError(
                message="Browser session runner is not running (session may have expired)"
            )
        return await self._request(
            handle, {"op": "action", "action_type": action_type, "arguments": arguments}
        )

    async def close_session(self, session_id: str) -> None:
        handle = self._handles.pop(session_id, None)
        if handle is None:
            return
        try:
            await self._request(handle, {"op": "close"})
        except BrowserError:
            pass  # Closing is best-effort; the process is terminated regardless.
        await self._terminate(handle)

    async def _request(self, handle: _RunnerHandle, payload: dict[str, Any]) -> dict[str, Any]:
        process = handle.process
        if process.stdin is None or process.stdout is None or process.returncode is not None:
            raise BrowserDriverUnavailable(message="Browser runner process is not running")
        async with handle.lock:
            process.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
            await process.stdin.drain()
            try:
                line = await asyncio.wait_for(
                    process.stdout.readline(),
                    timeout=self._settings.browser_action_timeout_seconds + 5,
                )
            except TimeoutError as exc:
                await self._terminate(handle)
                raise BrowserTimeout() from exc
        if not line:
            raise BrowserDriverUnavailable(message="Browser runner process exited unexpectedly")
        try:
            response = json.loads(line)
        except json.JSONDecodeError as exc:
            raise BrowserDriverError(message="Browser runner returned an invalid response") from exc
        if response.get("ok"):
            result = response.get("result")
            return result if isinstance(result, dict) else {}
        code = str(response.get("code", "browser.driver_error"))
        error_type = _ERROR_TYPES.get(code, BrowserDriverError)
        raise error_type(message=str(response.get("message", error_type.message)))

    async def _terminate(self, handle: _RunnerHandle) -> None:
        process = handle.process
        if process.returncode is None:
            process.kill()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                pass
