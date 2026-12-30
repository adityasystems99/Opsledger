# OpsLedger

Customer complaint resolution with safe refund execution: policy answers with citations, refund amounts computed by code instead of a language model, and human approval before any money moves.

**Status: Phase 0 of 9.** Only the skeleton exists: a web page that reports whether the API and database are up. Complaint handling, tools, approvals and refunds are not implemented yet, and nothing is deployed.

- [Architecture and delivery plan](docs/architecture-plan.md)
- [Phase 0 spike results](docs/spikes.md)

## Run locally

Needs Docker. First copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` to any letters and digits.

```bash
docker compose up -d --build --wait
```

| Service | Address |
|---|---|
| Web | http://127.0.0.1:3200 |
| API | http://127.0.0.1:8200/readyz |
| PostgreSQL with pgvector | 127.0.0.1:5433 |

Stop with `docker compose down`. Add `-v` to delete the database as well.

## Checks

API, in `apps/api` (needs [uv](https://docs.astral.sh/uv/)). The integration test is skipped unless `DATABASE_URL` is set, so pass the `.env` file:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run --env-file ../../.env pytest -q -rs
```

Web, in `apps/web` (needs Node 24):

```bash
npm ci
npm run lint && npm run typecheck && npm test && npm run build
```

CI runs the same checks, builds the API image and scans the git history for secrets.
