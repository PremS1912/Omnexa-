"""Database package."""

from .base import Base
from .session import close_db, get_engine, get_session, init_db
from .unit_of_work import UnitOfWork, get_unit_of_work

__all__ = [
    "Base",
    "get_engine",
    "get_session",
    "init_db",
    "close_db",
    "UnitOfWork",
    "get_unit_of_work",
]


def _ensure_models_imported() -> None:
    """Import domain models so they register with Base.metadata."""
    import omnexa.domains.agents.models  # noqa: F401
    import omnexa.domains.audit.models  # noqa: F401
    import omnexa.domains.auth.models  # noqa: F401
    import omnexa.domains.billing.models  # noqa: F401
    import omnexa.domains.browser.models  # noqa: F401
    import omnexa.domains.client_brain.models  # noqa: F401
    import omnexa.domains.competitor.models  # noqa: F401
    import omnexa.domains.content.models  # noqa: F401
    import omnexa.domains.conversations.models  # noqa: F401
    import omnexa.domains.finetuning.models  # noqa: F401
    import omnexa.domains.integrations.models  # noqa: F401
    import omnexa.domains.jobs.repository  # noqa: F401
    import omnexa.domains.models.models  # noqa: F401
    import omnexa.domains.opportunities.models  # noqa: F401
    import omnexa.domains.sandbox.models  # noqa: F401
    import omnexa.domains.self_healing.models  # noqa: F401
    import omnexa.domains.seo.models  # noqa: F401
    import omnexa.domains.tools.models  # noqa: F401
    import omnexa.domains.trends.models  # noqa: F401
    import omnexa.domains.workflows.models  # noqa: F401


_ensure_models_imported()
