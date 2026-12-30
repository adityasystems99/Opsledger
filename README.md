# OpsLedger

Customer complaint resolution with safe refund execution: policy answers with citations, refund amounts computed by code instead of a language model, and human approval before any money moves.

**Status: Phase 1 of 9, awaiting review.** Built: the database schema and migrations, ten policy documents, synthetic seed data, keyword and vector retrieval, and an evaluation skeleton. Not built: the rules engine, the three tools, the agent, approvals and refund execution. The web page only reports whether the API and database are up, and nothing is deployed.

- [Architecture and delivery plan](docs/architecture-plan.md)
- [Phase 1 report](docs/phase-1.md)
- [Database design](docs/database-schema.md) and [column reference](docs/schema-reference.md)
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

## Load the data

In `apps/api` (needs [uv](https://docs.astral.sh/uv/)). `setup` applies migrations, ingests the policies, seeds the synthetic data and builds the keyword index. Running it again changes nothing.

```bash
uv sync
uv run --env-file ../../.env python -m app.cli setup
uv run --env-file ../../.env python -m app.cli search "electronics return window"
```

For vector search as well, install the optional model (downloads about 70 MB on first use):

```bash
uv sync --extra embeddings
uv run --env-file ../../.env python -m app.cli index-policies --embedder fastembed
uv run --env-file ../../.env python -m app.cli search "my fruit arrived rotten" --embedder fastembed
```

## Evaluation

```bash
uv run --env-file ../../.env python -m evals.run
```

The 15 mandatory cases report `PENDING_IMPLEMENTATION` until the features they exercise exist. Their data and policy preconditions are checked now. Reports are written to `apps/api/evals/reports/`.

## Checks

API, in `apps/api`. Database tests are skipped unless `DATABASE_URL` is set, so pass the `.env` file. They create and drop their own `opsledger_test` and `opsledger_migrations` databases:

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
