"""Browser domain service (Phase 15).

Enforces, in order: enabled gate → tenant isolation → action/argument
validation → SSRF/allowlist → approval gate for external actions →
isolated driver execution → audit record. Model/tool output is data,
never authorization (ADR-0010); approval is an explicit API decision by
an authenticated user, per invocation.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.core.logging import get_logger
from omnexa.domains.auth.roles import require_org_admin
from omnexa.domains.browser.driver import BrowserDriver
from omnexa.domains.browser.exceptions import (
    BrowserActionNotFound,
    BrowserActionNotPending,
    BrowserDisabled,
    BrowserError,
    BrowserSessionClosed,
    BrowserSessionNotFound,
    BrowserUrlBlocked,
    BrowserValidationFailed,
)
from omnexa.domains.browser.models import BrowserAction, BrowserSession
from omnexa.domains.browser.repository import BrowserRepository
from omnexa.domains.browser.schemas import BrowserActionRequest, BrowserSessionCreate
from omnexa.domains.browser.security import (
    Resolver,
    host_is_allowed,
    normalize_allowed_hosts,
    resolve_public_addresses,
    validate_browser_url,
)
from omnexa.domains.browser.tools import (
    ACTION_ARGUMENTS,
    REQUIRED_ARGUMENTS,
    BrowserToolDefinition,
    tool_for_action,
)

logger = get_logger(__name__)

# Raw arguments for pending-approval actions, held in memory only so typed
# text/secrets are never persisted. If the API process restarts, approval
# fails explicitly and the action must be re-requested.
_PENDING_ARGUMENTS: dict[UUID, dict[str, Any]] = {}
# Pending approvals expire: a stale approval must never execute.
PENDING_APPROVAL_TTL_SECONDS = 900

_MAX_SELECTOR_LENGTH = 500
_MAX_TEXT_LENGTH = 10000


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class BrowserService:
    def __init__(
        self,
        session: AsyncSession,
        repo: BrowserRepository,
        driver: BrowserDriver,
        settings: Settings,
        *,
        actor_user_id: UUID | None = None,
        resolver: Resolver = resolve_public_addresses,
    ) -> None:
        self.session = session
        self.repo = repo
        self.driver = driver
        self.settings = settings
        self.actor_user_id = actor_user_id
        self.resolver = resolver

    # -- sessions ---------------------------------------------------------

    async def create_session(
        self, organization_id: UUID, data: BrowserSessionCreate
    ) -> BrowserSession:
        if not self.settings.browser_enabled:
            raise BrowserDisabled()
        allowed_hosts = normalize_allowed_hosts(data.allowed_hosts)
        self._check_global_ceiling(allowed_hosts)
        active = await self.repo.count_active_sessions(organization_id)
        if active >= self.settings.browser_max_sessions_per_org:
            raise BrowserValidationFailed(
                message="Browser session quota reached for this organization; "
                "close a session first."
            )
        browser_session = BrowserSession(
            organization_id=organization_id,
            created_by_user_id=self.actor_user_id,
            status="active",
            driver=self.driver.name,
            allowed_hosts=allowed_hosts,
        )
        await self.repo.create_session(browser_session)
        try:
            await self.driver.open_session(str(browser_session.id), allowed_hosts)
        except BrowserError:
            browser_session.status = "failed"
            browser_session.closed_at = _now()
            await self.session.commit()
            logger.warning(
                "browser.session.open_failed",
                organization_id=str(organization_id),
                session_id=str(browser_session.id),
                driver=self.driver.name,
            )
            raise
        logger.info(
            "browser.session.created",
            organization_id=str(organization_id),
            session_id=str(browser_session.id),
            driver=self.driver.name,
            allowed_hosts=allowed_hosts,
        )
        return browser_session

    async def get_session(self, organization_id: UUID, session_id: UUID) -> BrowserSession:
        browser_session = await self.repo.get_session(organization_id, session_id)
        if browser_session is None:
            raise BrowserSessionNotFound()
        return browser_session

    async def list_sessions(
        self, organization_id: UUID, *, limit: int = 20
    ) -> list[BrowserSession]:
        return await self.repo.list_sessions(organization_id, limit=limit)

    async def close_session(self, organization_id: UUID, session_id: UUID) -> BrowserSession:
        browser_session = await self.get_session(organization_id, session_id)
        if browser_session.status == "closed":
            return browser_session
        await self.driver.close_session(str(session_id))
        browser_session.status = "closed"
        browser_session.closed_at = _now()
        browser_session.updated_at = _now()
        await self.repo.flush()
        logger.info(
            "browser.session.closed",
            organization_id=str(organization_id),
            session_id=str(session_id),
        )
        return browser_session

    # -- actions ----------------------------------------------------------

    async def request_action(
        self, organization_id: UUID, session_id: UUID, request: BrowserActionRequest
    ) -> BrowserAction:
        """Execute a read action now, or record an external action for approval."""
        browser_session = await self._require_active_session(organization_id, session_id)
        tool = self._validate_action(request)
        await self._check_action_budget(organization_id, session_id)
        action = BrowserAction(
            organization_id=organization_id,
            session_id=session_id,
            actor_user_id=self.actor_user_id,
            action_type=tool.action_type,
            tool_name=tool.name,
            risk_class=tool.risk_class,
            arguments=self._redacted_arguments(tool.action_type, request.arguments),
            status="pending_approval" if tool.requires_approval else "approved",
        )
        await self.repo.create_action(action)
        if tool.requires_approval:
            _PENDING_ARGUMENTS[action.id] = dict(request.arguments)
            logger.info(
                "browser.action.approval_requested",
                organization_id=str(organization_id),
                session_id=str(session_id),
                action_id=str(action.id),
                tool_name=tool.name,
            )
            return action
        return await self._execute(browser_session, action, dict(request.arguments))

    async def approve_action(
        self, organization_id: UUID, session_id: UUID, action_id: UUID
    ) -> BrowserAction:
        browser_session = await self._require_active_session(organization_id, session_id)
        action = await self._require_pending_action(organization_id, session_id, action_id)
        await require_org_admin(
            self.session, organization_id, self.actor_user_id, requester_id=action.actor_user_id
        )
        arguments = _PENDING_ARGUMENTS.pop(action_id, None)
        if arguments is None:
            action.status = "failed"
            action.error = "Pending arguments are no longer available; re-request the action."
            action.finished_at = _now()
            await self.session.commit()
            raise BrowserValidationFailed(message=action.error)
        action.approved_by = self.actor_user_id
        action.approved_at = _now()
        logger.info(
            "browser.action.approved",
            organization_id=str(organization_id),
            session_id=str(session_id),
            action_id=str(action_id),
            approved_by=str(self.actor_user_id),
        )
        return await self._execute(browser_session, action, arguments)

    async def deny_action(
        self, organization_id: UUID, session_id: UUID, action_id: UUID
    ) -> BrowserAction:
        await self.get_session(organization_id, session_id)
        action = await self._require_pending_action(organization_id, session_id, action_id)
        await require_org_admin(
            self.session, organization_id, self.actor_user_id, requester_id=action.actor_user_id
        )
        _PENDING_ARGUMENTS.pop(action_id, None)
        action.status = "denied"
        action.finished_at = _now()
        await self.repo.flush()
        logger.info(
            "browser.action.denied",
            organization_id=str(organization_id),
            session_id=str(session_id),
            action_id=str(action_id),
        )
        return action

    async def list_actions(
        self, organization_id: UUID, session_id: UUID, *, limit: int = 100
    ) -> list[BrowserAction]:
        await self.get_session(organization_id, session_id)
        return await self.repo.list_actions(organization_id, session_id, limit=limit)

    # -- internals --------------------------------------------------------

    async def _execute(
        self,
        browser_session: BrowserSession,
        action: BrowserAction,
        arguments: dict[str, Any],
    ) -> BrowserAction:
        started = time.monotonic()
        try:
            if action.action_type == "navigate":
                validate_browser_url(
                    str(arguments.get("url", "")),
                    list(browser_session.allowed_hosts),
                    resolver=self.resolver,
                )
            result = await self.driver.perform(
                str(browser_session.id), action.action_type, arguments
            )
        except BrowserUrlBlocked as exc:
            action.status = "blocked"
            action.error = exc.message
            action.finished_at = _now()
            action.duration_ms = int((time.monotonic() - started) * 1000)
            await self.session.commit()  # Audit of denials must survive the error.
            logger.warning(
                "browser.action.blocked",
                organization_id=str(action.organization_id),
                session_id=str(action.session_id),
                action_id=str(action.id),
                tool_name=action.tool_name,
            )
            raise
        except BrowserError as exc:
            action.status = "failed"
            action.error = exc.message
            action.finished_at = _now()
            action.duration_ms = int((time.monotonic() - started) * 1000)
            await self.session.commit()
            logger.warning(
                "browser.action.failed",
                organization_id=str(action.organization_id),
                session_id=str(action.session_id),
                action_id=str(action.id),
                tool_name=action.tool_name,
                code=exc.code,
            )
            raise
        action.status = "completed"
        action.result = self._cap_result(result)
        action.finished_at = _now()
        action.duration_ms = int((time.monotonic() - started) * 1000)
        if isinstance(result.get("url"), str):
            browser_session.current_url = str(result["url"])
            browser_session.updated_at = _now()
        await self.repo.flush()
        logger.info(
            "browser.action.completed",
            organization_id=str(action.organization_id),
            session_id=str(action.session_id),
            action_id=str(action.id),
            tool_name=action.tool_name,
            duration_ms=action.duration_ms,
        )
        return action

    async def _require_active_session(
        self, organization_id: UUID, session_id: UUID
    ) -> BrowserSession:
        browser_session = await self.get_session(organization_id, session_id)
        if browser_session.status != "active":
            raise BrowserSessionClosed(
                message=f"Browser session is {browser_session.status}, not active."
            )
        return browser_session

    async def _require_pending_action(
        self, organization_id: UUID, session_id: UUID, action_id: UUID
    ) -> BrowserAction:
        action = await self.repo.get_action(organization_id, session_id, action_id)
        if action is None:
            raise BrowserActionNotFound()
        if action.status != "pending_approval":
            raise BrowserActionNotPending()
        created = action.created_at
        if created is not None:
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            if datetime.now(UTC) - created > timedelta(seconds=PENDING_APPROVAL_TTL_SECONDS):
                _PENDING_ARGUMENTS.pop(action_id, None)
                action.status = "expired"
                action.error = "Pending approval expired; re-request the action."
                action.finished_at = _now()
                await self.repo.flush()
                raise BrowserActionNotPending(
                    message="Pending approval expired; re-request the action."
                )
        return action

    async def _check_action_budget(self, organization_id: UUID, session_id: UUID) -> None:
        count = await self.repo.count_actions(organization_id, session_id)
        if count >= self.settings.browser_max_actions_per_session:
            raise BrowserValidationFailed(
                message="Browser session action limit reached; close and start a new session."
            )

    def _check_global_ceiling(self, allowed_hosts: list[str]) -> None:
        ceiling_raw = self.settings.browser_allowed_hosts.strip()
        if not ceiling_raw:
            if self.settings.is_production:
                raise BrowserValidationFailed(
                    message="Browser sessions are disabled: the operator "
                    "allowlist ceiling (BROWSER_ALLOWED_HOSTS) is empty."
                )
            return
        ceiling = normalize_allowed_hosts([part for part in ceiling_raw.split(",") if part.strip()])
        for pattern in allowed_hosts:
            bare = pattern[2:] if pattern.startswith("*.") else pattern
            if not host_is_allowed(bare, ceiling):
                raise BrowserValidationFailed(
                    message=f"Allowed host {pattern} exceeds the deployment allowlist ceiling"
                )

    def _validate_action(self, request: BrowserActionRequest) -> BrowserToolDefinition:
        tool = tool_for_action(request.action_type)
        if tool is None:
            raise BrowserValidationFailed(message=f"Unknown browser action: {request.action_type}")
        keys = set(request.arguments)
        unknown = keys - ACTION_ARGUMENTS[tool.action_type]
        if unknown:
            raise BrowserValidationFailed(
                message=f"Unknown arguments for {tool.name}: {sorted(unknown)}"
            )
        missing = REQUIRED_ARGUMENTS[tool.action_type] - keys
        if missing:
            raise BrowserValidationFailed(
                message=f"Missing arguments for {tool.name}: {sorted(missing)}"
            )
        for key, value in request.arguments.items():
            if not isinstance(value, str):
                raise BrowserValidationFailed(message=f"Argument {key} must be a string")
        selector = request.arguments.get("selector")
        if selector is not None and not (1 <= len(selector) <= _MAX_SELECTOR_LENGTH):
            raise BrowserValidationFailed(message="Selector length is invalid")
        text = request.arguments.get("text")
        if text is not None and len(text) > _MAX_TEXT_LENGTH:
            raise BrowserValidationFailed(message="Text argument is too long")
        return tool

    @staticmethod
    def _redacted_arguments(action_type: str, arguments: dict[str, Any]) -> dict[str, Any]:
        redacted = dict(arguments)
        if action_type == "type" and "text" in redacted:
            redacted["text"] = "[redacted]"
            redacted["text_length"] = len(str(arguments["text"]))
        return redacted

    def _cap_result(self, result: dict[str, Any]) -> dict[str, Any]:
        capped = dict(result)
        screenshot = capped.get("screenshot_b64")
        if (
            isinstance(screenshot, str)
            and len(screenshot) > self.settings.browser_max_screenshot_bytes
        ):
            capped["screenshot_b64"] = None
            capped["screenshot_truncated"] = True
        text = capped.get("text")
        if isinstance(text, str) and len(text) > self.settings.browser_max_extract_chars:
            capped["text"] = text[: self.settings.browser_max_extract_chars]
            capped["truncated"] = True
        return capped
