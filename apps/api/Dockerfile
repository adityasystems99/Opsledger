FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /usr/local/bin/uv

WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
# Needed only by the operator commands (python -m app.cli), never at application start-up.
COPY alembic.ini ./
COPY migrations ./migrations
COPY policies ./policies

RUN useradd --system --no-create-home opsledger
USER opsledger

# Render supplies PORT; 8000 is the local default.
CMD ["sh", "-c", "exec /srv/.venv/bin/uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
