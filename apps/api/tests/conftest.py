"""Test configuration and fixtures."""

import os
import sys
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

MIGRATIONS_DIR = str(
    Path(__file__).resolve().parent.parent / "migrations"
    if (Path(__file__).resolve().parent.parent / "migrations").exists()
    else Path(os.getcwd()) / "migrations"
)

# Local-only fallback used when neither TEST_DATABASE_URL nor DATABASE_URL is set.
# Host-based pytest can use this when a test Postgres is published (dev compose).
# Container-based pytest should set TEST_DATABASE_URL to postgres:5432.
# Production compose must not publish Postgres to the host.
_LOCAL_TEST_DATABASE_URL = "postgresql+psycopg://omnexa:changeme@127.0.0.1:5432/omnexa_test"


def _assert_test_database(url: str) -> str:
    """Refuse to run (and DROP tables) against a non-test database.

    The database name must contain "test". This guards the inherited
    DATABASE_URL fallback: pointing pytest at a real database must fail
    loudly here instead of dropping its tables in _reset_database().
    """
    from sqlalchemy.engine import make_url

    name = (make_url(url).database or "").lower()
    if "test" not in name:
        raise RuntimeError(
            f"Refusing to run tests against database {name!r}: the name must "
            "contain 'test'. Set TEST_DATABASE_URL to a disposable test database."
        )
    return url


def _resolve_test_database_url() -> str:
    """Prefer TEST_DATABASE_URL, then DATABASE_URL, then the local fallback."""
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return _assert_test_database(explicit)
    inherited = os.environ.get("DATABASE_URL")
    if inherited:
        return _assert_test_database(inherited)
    return _assert_test_database(_LOCAL_TEST_DATABASE_URL)


# Deterministic AI provider for tests: the app default is omniroute
# (ADR-0024), which would try to reach a real gateway. Tests that
# exercise provider selection construct Settings explicitly.
if "AI_PROVIDER" not in os.environ:
    os.environ["AI_PROVIDER"] = "test"
if "AUTH_ACCESS_TOKEN_SECRET" not in os.environ:
    os.environ["AUTH_ACCESS_TOKEN_SECRET"] = "dev-only-not-real-at-least-32-chars"
if "FILES_LOCAL_DIR" not in os.environ:
    import tempfile

    os.environ["FILES_LOCAL_DIR"] = tempfile.mkdtemp(prefix="omnexa-test-files-")
if "INTEGRATION_ENCRYPTION_KEY" not in os.environ:
    os.environ["INTEGRATION_ENCRYPTION_KEY"] = "012345678901234567890123456789012345678901"

TEST_DATABASE_URL = _resolve_test_database_url()
os.environ["TEST_DATABASE_URL"] = TEST_DATABASE_URL
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from omnexa.db.session import get_session  # noqa: E402
from omnexa.main import app  # noqa: E402
from omnexa.middleware.rate_limit import RateLimitMiddleware  # noqa: E402

if sys.platform == "win32":
    import asyncio

    policy_cls = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if policy_cls is not None:
        asyncio.set_event_loop_policy(policy_cls())


def _reset_database() -> None:
    """Drop all tables using a synchronous engine (test databases only)."""
    _assert_test_database(TEST_DATABASE_URL)
    sync_engine = sa.create_engine(TEST_DATABASE_URL)
    with sync_engine.connect() as conn:
        conn.execute(text("DROP TABLE IF EXISTS models CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS providers CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS messages CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS conversations CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS projects CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS refresh_tokens CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS organization_memberships CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS organizations CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS users CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS jobs CASCADE"))
        for table in ("website_audits", "client_profiles", "creator_items", "subscriptions"):
            conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
        for table in (
            "integration_webhook_events",
            "integration_audit_records",
            "integration_action_idempotency",
            "integration_action_approvals",
            "integration_oauth_states",
            "integration_connections",
            "integration_definitions",
        ):
            conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS tools CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS tool_executions CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS agent_delegations CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS agent_definitions CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS agent_runs CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS agent_steps CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS sandbox_sessions CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS browser_actions CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS browser_sessions CASCADE"))
        for table in (
            "training_jobs",
            "model_adapters",
            "eval_comparisons",
            "eval_runs",
            "eval_cases",
            "eval_suites",
            "training_examples",
            "training_datasets",
        ):
            conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
        for table in (
            "content_approvals",
            "content_citations",
            "content_drafts",
            "content_briefs",
            "opportunity_outcomes",
            "opportunity_decisions",
            "daily_briefs",
            "opportunity_evidences",
            "opportunities",
            "trend_watchlists",
            "trend_scores",
            "trend_signals",
            "trend_clusters",
            "market_signals",
            "competitor_keyword_rankings",
            "markets",
            "competitors",
            "seo_url_inspections",
            "seo_metric_observations",
            "seo_site_connections",
            "seo_issues",
            "seo_links",
            "seo_pages",
            "seo_crawls",
            "workflow_approvals",
            "workflow_step_runs",
            "workflow_runs",
            "workflow_definitions",
            "routing_audit_records",
            "routing_rules",
            "model_routing_policies",
            "platform_usage_records",
            "system_settings",
            "admin_audit_logs",
            "converged_recommendations",
            "converged_intelligence_runs",
            "feature_flags",
        ):
            conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS document_chunks CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS stored_files CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS memory_records CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS alembic_version CASCADE"))
        conn.commit()
    sync_engine.dispose()


def _alembic_upgrade() -> None:
    """Run Alembic migrations to head."""
    alembic_cfg = Config()
    alembic_cfg.set_main_option("script_location", MIGRATIONS_DIR)
    command.upgrade(alembic_cfg, "head")


def _alembic_head() -> str | None:
    """Return the current head revision id declared by the migration chain."""
    try:
        alembic_cfg = Config()
        alembic_cfg.set_main_option("script_location", MIGRATIONS_DIR)
        return ScriptDirectory.from_config(alembic_cfg).get_current_head()
    except Exception:
        return None


def _alembic_version() -> str | None:
    """Get current alembic version."""
    try:
        sync_engine = sa.create_engine(TEST_DATABASE_URL)
        with sync_engine.connect() as conn:
            result = conn.execute(text("SELECT version_num FROM alembic_version"))
            return result.scalar()
    except Exception:
        return None


def _tables_exist() -> bool:
    """Check if key tables exist."""
    try:
        sync_engine = sa.create_engine(TEST_DATABASE_URL)
        with sync_engine.connect() as conn:
            result = conn.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name IN ('users', 'organizations', 'tools')"
                )
            )
            return result.scalar() >= 3
    except Exception:
        return False


def _ensure_schema() -> None:
    """Ensure the database schema is migrated to the current head.

    Compares the stamped revision against the chain's true head so the check
    stays correct as new migrations are added.
    """
    version = _alembic_version()
    head = _alembic_head()
    if head is not None and version == head and _tables_exist():
        return
    _reset_database()
    _alembic_upgrade()


@pytest_asyncio.fixture(scope="session")
async def engine():
    """Create a shared engine for the test session."""
    _ensure_schema()
    _engine = create_async_engine(TEST_DATABASE_URL, echo=False, pool_size=1)
    yield _engine
    await _engine.dispose()


@pytest.fixture(scope="session")
def test_session_factory(engine):
    """Create a session factory for the test session."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture()
async def session(test_session_factory) -> AsyncGenerator[AsyncSession, None]:
    """Provide a test session with rollback after each test."""
    async with test_session_factory() as sess:
        yield sess
        await sess.rollback()


def _reset_rate_limit() -> None:
    """Reset the in-memory test rate limiter between isolated requests."""
    stack = app.middleware_stack
    while stack is not None:
        if isinstance(stack, RateLimitMiddleware):
            stack.reset()
            return
        stack = getattr(stack, "app", None)


@pytest_asyncio.fixture()
async def async_client(session) -> AsyncGenerator[AsyncClient, None]:
    """Create an async test client with a real database session."""

    async def _get_session_override() -> AsyncGenerator[AsyncSession, None]:
        yield session

    app.dependency_overrides[get_session] = _get_session_override
    _reset_rate_limit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
    _reset_rate_limit()


async def make_approver_headers(client, session, org_id, role="admin"):
    """Register a second user and make them an admin of ``org_id``.

    Approval paths enforce separation of duties (approver != requester,
    admin/owner role), so tests that exercise approvals need a distinct
    approver. Returns auth headers selecting ``org_id``.
    """
    import uuid as _uuid

    from omnexa.domains.auth.models import OrganizationMembership

    email = f"approver-{_uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    body = reg.json()
    session.add(
        OrganizationMembership(
            user_id=_uuid.UUID(body["user"]["id"]),
            organization_id=_uuid.UUID(str(org_id)),
            role=role,
        )
    )
    await session.commit()
    return {
        "Authorization": f"Bearer {body['tokens']['access_token']}",
        "X-Organization-ID": str(org_id),
    }


async def org_id_for_token(client, token):
    """Organization id of a registered user's own org."""
    resp = await client.get(
        "/api/v1/organizations/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["organizations"][0]["id"]


@pytest.fixture(autouse=True)
def _reset_shared_breakers():
    """Shared app-scoped breakers must not leak between tests."""
    try:
        from omnexa.domains.ai_gateway.service import _SHARED_BREAKERS

        _SHARED_BREAKERS.clear()
    except Exception:
        pass
    yield
