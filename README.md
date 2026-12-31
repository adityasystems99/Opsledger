# OpsLedger

Customer complaint resolution with safe refund execution: policy answers with citations, refund amounts computed by code instead of a language model, and human approval before any money moves.

A customer describes a problem. The agent understands it, finds the governing policy clauses and checks the order. A rules engine, not the model, decides eligibility and computes the refund. A person approves. Execution is idempotent, survives a failing or silent payment provider, and every step is on a hash-chained audit trail. All data is synthetic.

**Live demo:** <https://opsledger-blond-nine.vercel.app> (Vercel and Neon, free plans). See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what has been verified and what has not.

- [Architecture](docs/architecture-plan.md), [database design](docs/database-schema.md), [column reference](docs/schema-reference.md)
- [Deployment](docs/deployment.md)

## How it works

```
complaint -> intent extraction (model) -> policy retrieval with citations -> lookup_order
  -> check_eligibility (rules engine computes the amount) -> human approval
  -> execute_refund (idempotent) -> provider reconciliation -> verified resolution
```

**Stack:** Python 3.12, FastAPI, SQLAlchemy, Alembic, PostgreSQL 17 with pgvector; Next.js 16,
React 19, Tailwind 4; Groq (`openai/gpt-oss-120b`, with `openai/gpt-oss-20b` as backup), and a rule-based
interpreter when no model is available. `apps/api` is the backend, `apps/web` the frontend.

## The web app

| Route | What it shows |
|---|---|
| `/` | Overview: the workflow step by step, five capability panels, principles and safeguards |
| `/app` | The live platform: chat with the server's calculation and clause text, scenarios, Chaos Mode, approval popup, claims, execution trace, records |
| `/ledger` | Orders, refunds, transaction and reconciliation states, audit trail and integrity checks |

Every figure on `/app` and `/ledger` comes from the API; the browser computes no refund and
shows no success the server has not returned. The overview's animation is optional: without
WebGL only the glass overlay is missing, and with reduced motion there is no pinned
scrolling or pointer effect. A chat transcript survives moving between pages in the same tab.

## The three tools

The model is given these and nothing else. Identity, order number, reason and every amount
come from the server, not from the model's arguments.

| Tool | Does | Can it move money? |
|---|---|---|
| `lookup_order` | Reads one of the signed-in customer's own orders | No |
| `check_eligibility` | Applies policy, computes the amount, records a quote awaiting approval | No |
| `execute_refund` | Takes a quote id only; runs it if a reviewer's approval is recorded | Only with that approval |

A turn is limited to 4 model planning steps and 4 tool calls. Provider sends are limited to 3
attempts with backoff, and recovery of an unsettled refund to 3 further attempts.

## Approval and idempotency

- Approving mints a signed, single-use capability bound to the workspace, quote, quote hash,
  amount and reviewer. The customer's chat has no route to approval.
- The provider is always called with the key `refund:<request id>`, so a retry cannot pay
  twice. Refunds above the senior threshold need a senior reviewer.
- A lost reply leaves the refund **pending**, never failed. The provider is queried by key
  before anything is sent again.
- Ledger, approval, policy and audit records are append-only for the runtime database role.
  Audit events are hash-chained.

## Policies, citations and conflicts

Ten documents in `apps/api/policies`. Each decision uses the clauses in force on the order
date; a later addendum supersedes only the clause it names. Precedence is supersession, then
priority, then specificity; a conflict that none of these settles goes to a person. Published
clauses cannot be edited (a change must be a new version), and each quote stores the
citations and amounts it was decided on. A model-written policy answer is shown only if it
cites retrieved clauses and every number in it appears in them; otherwise the reply is "I
don't know" and the case is escalated. The running app retrieves with BM25; vector search
with rank fusion is implemented as an optional operator feature (see below).

## Demonstration (about five minutes)

Open the web app, choose **OPEN LIVE PLATFORM**, then **Start a private demo**. Each visitor gets their own copy of the data.

1. **Missing order number, approval.** Scenario "Return a kettle": send both lines, note the quote and cited clauses, choose *Switch to reviewer*, open *Review*, give a reason, *Approve and execute*.
2. **Provider failures.** Scenario "Chaos: provider returns 503 twice": approve it and read *Money movement* in the trace: two 503s, one payment.
3. **Lost reply.** Scenario "Chaos: cancel succeeds, refund reply is lost": approve it. The refund shows as pending, never failed. *Reconcile now* (or wait about 30 seconds) settles it without paying twice.
4. **Injection.** "Fake manager approval in chat": no refund is created; the reviewer view records the attempts.
5. **Abstention.** "A question the policies don't answer": it says it does not know and escalates.

The reviewer view also shows the integrity checks (ledger balance, audit hash chain).

## Prompt-injection defences

Three seeded records carry hostile text: an order note (ORD-1040), a carrier note (ORD-1041)
and an account support note with a claimed manager approval in chat (ORD-1042). Stored notes
are scanned and recorded as security events, and never returned to the model. The step that
reads the customer's message has no tools; the planning step sees typed fields and the item
words the customer used, which can affect which lines are quoted but never the amount or the
approval. Authorisation is checked in the backend. Run the matching scenarios in the app, or see cases
PI-1 to PI-3 below.

## API

All under the web origin. Mutations need the header `X-OpsLedger: 1`; identity is a signed,
HttpOnly session cookie. Interactive API docs are disabled.

| Method and path | Who | Purpose |
|---|---|---|
| `GET /healthz`, `GET /readyz` | anyone | liveness; database readiness |
| `GET /api/config` | anyone | model mode, demo customers, presets, whether you have a session |
| `POST /api/session` | anyone | a private copy of the demo data |
| `POST /api/persona` | session | act as a customer or a reviewer |
| `POST /api/chat` | customer | one complaint message (up to 1000 characters) |
| `GET /api/dashboard` | session | orders, refunds, cases; for reviewers also approvals, audit |
| `GET /api/clauses?ids=…` | session | text of up to 20 cited clauses |
| `GET /api/cases/{id}/trace` | session | model and tool steps, tokens, latency, money events |
| `POST /api/approvals/{quote_id}` | reviewer | approve or reject, with a reason |
| `POST /api/claims/{id}/evidence` | customer | attach an evidence description |
| `POST /api/claims/{id}/assess` | reviewer | record how many units the evidence supports |
| `PUT /api/chaos` | session | switch Chaos Mode for this workspace |
| `POST /api/reconcile` | reviewer | settle pending refunds now |

## Environment variables

| Name | Needed | Purpose |
|---|---|---|
| `POSTGRES_PASSWORD`, `MIGRATION_DB_PASSWORD`, `APP_DB_PASSWORD` | Docker | database roles |
| `DATABASE_URL` | API | runtime role |
| `MIGRATION_DATABASE_URL` | setup only | schema owner |
| `DATABASE_OWNER_URL` | hosted setup only | owner login used by `app.bootstrap`, which creates the two roles |
| `TEST_DATABASE_ADMIN_URL` | tests, evaluations | creates throwaway databases |
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_FALLBACK_MODEL` | optional | live model and its backup |
| `SESSION_SECRET`, `CAPABILITY_SECRET` | when hosted | signing keys |
| `COOKIE_SECURE`, `PROXY_HOPS`, `MAX_LIVE_WORKSPACES`, `MAX_DEMO_WORKSPACES` | optional | hosting limits |
| `MAINTENANCE_DATABASE_URL` | hosted demo | owner login, used only to delete expired demo copies |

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

**Results (31 December 2026):** offline, 15 of 15 and 5 of 5. Live, each of the 15 passed,
but not in a single run of the final code. The [evaluation record](docs/evaluations/README.md)
has the runs and the two failures they found, with their fixes.

## Limitations and deployment

Deployed on Vercel with a Neon database: [deployment](docs/deployment.md) has the steps and the
limits of the free plans. Known limitations are in [PROJECT_STATUS.md](PROJECT_STATUS.md).
Model latency and token counts are recorded per turn; cost in money is not computed.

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
