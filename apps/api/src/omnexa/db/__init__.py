"""Database package."""

from .base import Base
from .session import close_db, get_engine, get_session, init_db
from .unit_of_work import UnitOfWork, get_unit_of_work

__all__ = [
    'Base',
    'get_engine',
    'get_session',
    'init_db',
    'close_db',
    'UnitOfWork',
    'get_unit_of_work',
]


def _ensure_models_imported() -> None:
    """Import domain models so they register with Base.metadata."""
    import omnexa.domains.auth.models  # noqa: F401
    import omnexa.domains.integrations.models  # noqa: F401
    import omnexa.domains.jobs.repository  # noqa: F401


_ensure_models_imported()
