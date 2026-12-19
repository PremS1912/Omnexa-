"""Browser domain dependencies (Phase 15).

Driver selection is config-gated and fail-closed:
- ``BROWSER_ENABLED=false`` (default) → disabled driver, explicit 503.
- ``BROWSER_DRIVER=playwright`` → subprocess runner (browser out-of-process).
- ``BROWSER_DRIVER=fake`` → deterministic fake, non-production only.
"""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.browser.driver import BrowserDriver, DisabledBrowserDriver, FakeBrowserDriver
from omnexa.domains.browser.exceptions import BrowserDisabled
from omnexa.domains.browser.repository import BrowserRepository
from omnexa.domains.browser.service import BrowserService
from omnexa.domains.browser.subprocess_driver import SubprocessBrowserDriver

# One driver instance per process so subprocess runner handles survive
# across requests (sessions are stateful).
_driver: BrowserDriver | None = None
_driver_key: tuple[bool, str] | None = None


def build_driver(settings: Settings) -> BrowserDriver:
    global _driver, _driver_key
    key = (settings.browser_enabled, settings.browser_driver)
    if _driver is not None and _driver_key == key:
        return _driver
    if not settings.browser_enabled:
        driver: BrowserDriver = DisabledBrowserDriver()
    elif settings.browser_driver == "playwright":
        driver = SubprocessBrowserDriver(settings)
    elif settings.browser_driver == "fake":
        if settings.app_env.lower() == "production":
            raise BrowserDisabled(message="The fake browser driver must not be used in production.")
        driver = FakeBrowserDriver()
    else:
        raise BrowserDisabled(message=f"Unknown BROWSER_DRIVER value: {settings.browser_driver!r}")
    _driver, _driver_key = driver, key
    return driver


async def get_browser_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> BrowserRepository:
    return BrowserRepository(session)


async def get_browser_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_user: Annotated[User, Depends(get_current_user)],
    repo: Annotated[BrowserRepository, Depends(get_browser_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> BrowserService:
    return BrowserService(
        session, repo, build_driver(settings), settings, actor_user_id=auth_user.id
    )


async def get_organization_id(request: Request) -> uuid.UUID:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise ValueError("No organization context")
    return uuid.UUID(str(org_id))
