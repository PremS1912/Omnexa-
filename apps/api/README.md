# OMNEXA API

FastAPI backend for the OMNEXA platform.

## Development

```bash
# Install dependencies
pip install -e ".[dev]"

# Run migrations
alembic upgrade head

# Start development server
uvicorn omnexa.main:app --reload
```

## Testing

```bash
# Run tests
pytest

# Run with coverage
pytest --cov=omnexa
```

## Migrations

```bash
# Create a new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head
```