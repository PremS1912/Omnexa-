"""Generate the committed OpenAPI contract from the FastAPI application."""

from __future__ import annotations

import argparse
import importlib
import logging
import os
from pathlib import Path
from typing import Any

from fastapi.openapi.utils import get_openapi

logger = logging.getLogger(__name__)
yaml: Any = __import__('yaml')


def _configure_development_defaults() -> None:
    """Allow local contract generation without overriding production settings."""
    if os.environ.get('APP_ENV', 'development') != 'development':
        return
    os.environ.setdefault(
        'DATABASE_URL',
        'postgresql+psycopg://omnexa:changeme@127.0.0.1:5432/omnexa',
    )
    os.environ.setdefault('AUTH_ACCESS_TOKEN_SECRET', 'dev-only-not-real')


def generate_openapi(output_path: Path) -> None:
    """Write the current application schema as deterministic YAML."""
    _configure_development_defaults()
    app = importlib.import_module('omnexa.main').app

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        yaml.safe_dump(schema, sort_keys=True, allow_unicode=True, width=100),
        encoding='utf-8',
    )


def main() -> None:
    """Run the OpenAPI generator."""
    parser = argparse.ArgumentParser(description=__doc__)
    default_output = Path(__file__).resolve().parents[3] / 'packages' / 'contracts' / 'openapi.yaml'
    parser.add_argument('--output', type=Path, default=default_output)
    args = parser.parse_args()
    generate_openapi(args.output)
    logger.info('Generated OpenAPI contract at %s', args.output)


if __name__ == '__main__':
    main()
