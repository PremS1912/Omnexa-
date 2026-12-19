"""Browser / computer-use domain public interface (Phase 15).

Deliberately light: the isolated runner process imports
``omnexa.domains.browser.runner`` with a scrubbed environment (no API
secrets), so this package must not eagerly import models/service/config.
Import those from their submodules directly.
"""

from .driver import BrowserDriver, DisabledBrowserDriver, FakeBrowserDriver
from .exceptions import (
    BrowserActionNotFound,
    BrowserActionNotPending,
    BrowserApprovalRequired,
    BrowserDisabled,
    BrowserDriverError,
    BrowserDriverUnavailable,
    BrowserError,
    BrowserSessionClosed,
    BrowserSessionNotFound,
    BrowserTimeout,
    BrowserUrlBlocked,
    BrowserValidationFailed,
)
from .tools import BROWSER_TOOLS, is_browser_tool, tool_for_name

__all__ = [
    "BROWSER_TOOLS",
    "BrowserActionNotFound",
    "BrowserActionNotPending",
    "BrowserApprovalRequired",
    "BrowserDisabled",
    "BrowserDriver",
    "BrowserDriverError",
    "BrowserDriverUnavailable",
    "BrowserError",
    "BrowserSessionClosed",
    "BrowserSessionNotFound",
    "BrowserTimeout",
    "BrowserUrlBlocked",
    "BrowserValidationFailed",
    "DisabledBrowserDriver",
    "FakeBrowserDriver",
    "is_browser_tool",
    "tool_for_name",
]
