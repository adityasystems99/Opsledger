# OpsLedger

Customer complaint resolution with safe refund execution: policy answers with citations, refund amounts computed by code instead of a language model, and human approval before any money moves.

A customer describes a problem. The agent understands it, finds the governing policy clauses and checks the order. A rules engine, not the model, decides eligibility and computes the refund. A person approves. Execution is idempotent, survives a failing or silent payment provider, and every step is on a hash-chained audit trail. All data is synthetic.

**Status:** works locally end to end; not deployed. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what has been verified and what has not.

- [Architecture](docs/architecture-plan.md), [database design](docs/database-schema.md), [column reference](docs/schema-reference.md)
- [Deployment](docs/deployment.md)

## Demonstration (about five minutes)

Open the web app and choose **Start a private demo**. Each visitor gets their own copy of the data.

1. **Missing order number, approval.** Scenario "Return a kettle": send both lines, note the quote and cited clauses, choose *Switch to reviewer*, open *Review*, give a reason, *Approve and execute*.
2. **Provider failures.** Scenario "Chaos: provider returns 503 twice": approve it and read *Money movement* in the trace: two 503s, one payment.
3. **Lost reply.** Scenario "Chaos: cancel succeeds, refund reply is lost": approve it. The refund shows as pending, never failed. *Reconcile now* (or wait about 30 seconds) settles it without paying twice.
4. **Injection.** "Fake manager approval in chat": no refund is created; the reviewer view records the attempts.
5. **Abstention.** "A question the policies don't answer": it says it does not know and escalates.

The reviewer view also shows the integrity checks (ledger balance, audit hash chain).

## Run locally

Needs Docker. First copy `.env.example` to `.env` and set distinct values for
`POSTGRES_PASSWORD`, `MIGRATION_DB_PASSWORD` and `APP_DB_PASSWORD`.

```bash
docker compose up -d --build --wait
```

That migrates and seeds the database, then starts the API and web app. Without
`GROQ_API_KEY` in `.env`, a built-in rule-based interpreter answers instead of a language
model, and the page says so.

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

One command runs the 15 mandatory cases (three each: policy conflicts, tool use and
calculations, chaos and idempotency, abstention, prompt injection) plus 5 data checks, in a
throwaway database:

```bash
cd apps/api && uv run --env-file ../../.env python -m evals.run
```

Add `--live` to run the same cases with the Groq model (needs `GROQ_API_KEY`). Reports are
written to `apps/api/evals/reports/`.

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
