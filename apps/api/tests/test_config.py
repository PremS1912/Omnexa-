"""Settings normalization tests (managed-Postgres connection strings)."""

import pytest

from omnexa.core.config import Settings


@pytest.mark.parametrize(
    ("given", "expected_scheme"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg"),
        ("postgres://u:p@host:5432/db", "postgresql+psycopg"),
        ("postgresql+psycopg://u:p@host:5432/db", "postgresql+psycopg"),
    ],
)
def test_database_url_normalized_to_psycopg(
    monkeypatch: pytest.MonkeyPatch, given: str, expected_scheme: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", given)
    monkeypatch.setenv("AUTH_ACCESS_TOKEN_SECRET", "test-secret-at-least-32-characters-long")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.database_url.split("://", 1)[0] == expected_scheme
    assert settings.database_url.endswith("u:p@host:5432/db")
