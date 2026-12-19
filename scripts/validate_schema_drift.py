"""Reflect the live DB schema and compare it with ORM metadata.

Exit non-zero on any drift so it can gate deployment validation:
  - tables present in the model but missing from the database (and vice-versa)
  - columns present in one but not the other
  - UNIQUE constraints that the model declares but the schema lacks (and vice-versa)

The API package is imported by resolving the repository layout from this
file's own location, so the script is independent of the invocation directory.
"""

import os
import sys

# Provide safe defaults so the script can run locally; CI supplies real values.
os.environ.setdefault("AUTH_ACCESS_TOKEN_SECRET", "ci-test-secret")
os.environ.setdefault(
    "INTEGRATION_ENCRYPTION_KEY",
    "012345678901234567890123456789012345678901",
)
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://omnexa:changeme@localhost:5432/omnexa",
)

_HERE = os.path.abspath(os.path.dirname(__file__))
_API_DIR = os.path.abspath(os.path.join(_HERE, "..", "apps", "api"))
sys.path.insert(0, os.path.join(_API_DIR, "src"))
sys.path.insert(0, _API_DIR)

from sqlalchemy import MetaData, create_engine  # noqa: E402
from sqlalchemy.schema import UniqueConstraint  # noqa: E402

from omnexa.db.base import Base  # noqa: E402
from omnexa.main import app as _app  # noqa: E402,F401

DB_URL = os.environ["DATABASE_URL"]

model_metadata = Base.metadata
reflected = MetaData()
engine = create_engine(DB_URL)


def _unique_sets(table) -> set[frozenset[str]]:
    """Return column-sets that enforce uniqueness in the table.

    Uniqueness can be expressed in the metadata or on disk as either a UNIQUE
    constraint or a unique index (SQLAlchemy stores ``unique=True`` column
    arguments as one or the other depending on context), so both are gathered.
    The primary key is excluded.
    """
    sets: set[frozenset[str]] = set()
    for constraint in table.constraints:
        if isinstance(constraint, UniqueConstraint):
            cols = frozenset(str(c.name) for c in constraint.columns)
            if cols:
                sets.add(cols)
    for index in table.indexes:
        if getattr(index, "unique", False):
            cols = frozenset(str(c.name) for c in index.columns)
            if cols:
                sets.add(cols)
    return sets


try:
    reflected.reflect(bind=engine)

    model_tables = {t.name: t for t in model_metadata.tables.values()}
    refl_tables = {t.name: t for t in reflected.tables.values()}
    problems: list[str] = []

    for name in sorted(set(model_tables) | set(refl_tables)):
        if name == "alembic_version":
            continue
        if name not in refl_tables:
            problems.append(f"MISSING IN DB: table {name!r} (defined in models but not in schema)")
            continue
        if name not in model_tables:
            problems.append(f"MISSING IN MODELS: table {name!r} (in schema but not in ORM models)")
            continue

        model_cols = {c.name for c in model_tables[name].columns}
        refl_cols = {c.name for c in refl_tables[name].columns}
        # Optional pgvector column (migration 0025): present only where
        # the extension exists, deliberately unmapped on the ORM model
        # so JSONB-only databases keep working. Not drift.
        if name == "document_chunks":
            refl_cols.discard("embedding_vector")
        for col in sorted(model_cols - refl_cols):
            problems.append(f"MISSING COLUMN: {name}.{col} in models but not in DB")
        for col in sorted(refl_cols - model_cols):
            problems.append(f"EXTRA COLUMN: {name}.{col} in DB but not in models")

        model_uniques = _unique_sets(model_tables[name])
        refl_uniques = _unique_sets(refl_tables[name])
        for cols in sorted(model_uniques - refl_uniques, key=lambda s: sorted(s)):
            problems.append(
                f"MISSING UNIQUE: {name}({', '.join(sorted(cols))}) in models but not in DB"
            )
        for cols in sorted(refl_uniques - model_uniques, key=lambda s: sorted(s)):
            problems.append(
                f"EXTRA UNIQUE: {name}({', '.join(sorted(cols))}) in DB but not in models"
            )

    if problems:
        print("SCHEMA DRIFT DETECTED:")
        for problem in problems:
            print(f"  - {problem}")
        raise SystemExit(1)

    print(
        "OK: model metadata and live schema agree "
        f"({len(model_tables)} model tables, {len(refl_tables)} reflected tables)."
    )
finally:
    engine.dispose()
