# OpsLedger

Customer complaint resolution with safe refund execution: policy answers with citations, refund amounts computed by code instead of a language model, and human approval before any money moves.

**Status: Phase 1 of 9, awaiting review.** Built: the database schema and migrations, ten policy documents, synthetic seed data, keyword retrieval, optional vector retrieval tooling, and an evaluation skeleton. The Docker API does not expose policy retrieval; pgvector being installed does not make hybrid retrieval deployment-ready. Not built: the rules engine, the three tools, the agent, approvals and refund execution. The web page only reports whether the API and database are up, and nothing is deployed.

- [Architecture and delivery plan](docs/architecture-plan.md)
- [Database design](docs/database-schema.md) and [column reference](docs/schema-reference.md)
- [Phase 0 spike results](docs/spikes.md)

## Run locally

Needs Docker. First copy `.env.example` to `.env` and set distinct values for
`POSTGRES_PASSWORD`, `MIGRATION_DB_PASSWORD` and `APP_DB_PASSWORD`.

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

The database bootstrap role is a PostgreSQL superuser used only inside the database
container. `opsledger_migrator` owns schema objects and is used only by Alembic.
`opsledger_app` is the non-superuser runtime and seed role; it cannot update or delete any
append-only table, so `seed --reset` connects with `MIGRATION_DATABASE_URL`.

**Upgrading a database created before these roles existed:** add `MIGRATION_DB_PASSWORD` and
`APP_DB_PASSWORD` to `.env`, replace its `DATABASE_URL` with the three URLs from
`.env.example`, then run the steps below. The third one rebuilds the synthetic workspace.

```bash
docker compose up -d --wait db
docker compose exec -T db sh -c "sh /docker-entrypoint-initdb.d/10-create-roles.sh"
cd apps/api && uv sync && uv run --env-file ../../.env python -m app.cli setup --reset
cd ../.. && docker compose up -d --build --wait
```

In `apps/api` (needs [uv](https://docs.astral.sh/uv/)). `setup` applies migrations with
`MIGRATION_DATABASE_URL`, then ingests policies, seeds synthetic data and builds the keyword
index with `DATABASE_URL`. Running it again changes nothing.

```bash
uv sync
uv run --env-file ../../.env python -m app.cli setup
uv run --env-file ../../.env python -m app.cli search "earbuds return policy" --category ELECTRONICS --reason CHANGE_OF_MIND
```

`--region`, `--tier`, `--category` and `--reason` filter candidates using clause metadata;
`--date` applies effective dates and active supersession. Scores rank evidence candidates;
they are not confidence probabilities or proof that a clause supports an answer.

Vector retrieval is an optional operator capability, not a feature served by the Docker API.
The API image does not include `fastembed`, does not load a model, and only checks that the
PostgreSQL vector extension exists. The HashingEmbedder tests exercise pgvector plumbing but
do not establish semantic search quality or production deployment readiness. For a local
operator experiment, install the optional model (downloads about 70 MB on first use):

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

API, in `apps/api`. Database tests require `DATABASE_URL` (runtime), `MIGRATION_DATABASE_URL`
and `TEST_DATABASE_ADMIN_URL`; they create and drop uniquely named throwaway databases:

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
