# OpsLedger

Customer complaint resolution with safe refund execution: policy answers with citations, refund amounts computed by code instead of a language model, and human approval before any money moves.

A customer describes a problem. The agent understands it, finds the governing policy clauses and checks the order. A rules engine, not the model, decides eligibility and computes the refund. A person approves. Execution is idempotent, survives a failing or silent payment provider, and every step is on a hash-chained audit trail. All data is synthetic.

**Live demo:** <https://opsledger-blond-nine.vercel.app> (Vercel and Neon, free plans). See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what has been verified and what has not.

The screenshot below is from a local run.

![A test refund after approval: succeeded, one payment, with its execution trace](docs/screenshots/test-order-result.png)

- [Architecture](docs/architecture-plan.md), [database design](docs/database-schema.md), [column reference](docs/schema-reference.md)
- [Deployment](docs/deployment.md)

## Architecture

```mermaid
flowchart LR
  B[Browser<br/>Next.js] -->|same origin /api| A[FastAPI]
  A --> G[Agent turn]
  G -->|understand, draft| M[Model or rule-based interpreter]
  G --> T1[lookup_order]
  G --> T2[check_eligibility]
  T2 --> R[Rules engine]
  R --> P[Policy clauses<br/>BM25 retrieval]
  T2 --> Q[Quote awaiting approval]
  G --> V{Grounding check}
  V -->|fails| H[A person]
  Q --> W[Reviewer approves]
  W --> X[execute_refund<br/>single-use capability]
  X --> S[Payment provider<br/>simulated]
  X --> C[Reconciliation]
  A --> D[(PostgreSQL<br/>ledger, audit chain, traces)]
```

The model reads the message and may choose tools. It never supplies an identity, an amount or
an approval: those come from the session, the rules engine and a reviewer.

**Stack:** Python 3.12, FastAPI, SQLAlchemy, Alembic, PostgreSQL 17 with pgvector; Next.js 16,
React 19, Tailwind 4; Groq (`openai/gpt-oss-120b`, with `openai/gpt-oss-20b` as backup), and a
rule-based interpreter when no model is available. `apps/api` is the backend, `apps/web` the
frontend.

## The web app

| Route | What it does |
|---|---|
| `/` | Overview of the workflow and safeguards (presentation only) |
| `/app` | Chat, scenarios, Chaos Mode, approval popup, claims, execution trace, latency and cost, records with filters, order details |
| `/test-order` | Create a test order and take it through preview, confirmation, approval and result |
| `/ledger` | Orders, refunds, transaction and reconciliation states, audit trail and integrity checks |
| `/evals` | Recorded results of the 15 required cases, by group and configuration |

Every figure on `/app`, `/test-order` and `/ledger` comes from the API; the browser computes no
refund and shows no success the server has not returned. `/evals` shows recorded runs, not a
live measurement.

## Main workflows

**Get help with an order.** On `/app`, start a private demo, then type the problem or choose a
guided scenario. The reply shows the calculation and the cited clauses.

**Test order, start to finish.** On `/test-order`: choose a sample customer, pick products and a
delivery state, *Preview order*, *Confirm and save order*. Then *Preview decision* (read-only),
answer "has the item been
opened?" if asked, *Request this refund* and confirm, *Review as reviewer*, give a reason and *Approve and execute*.
*Send again (safe retry)* shows that the payment count stays at 1. For a pending state, use
*The refund reply is lost after cancelling*, then *Reconcile now*.

**Order details and delivery note.** In *Records*, choose *Open* on an order: payment, shipment
history, refunds, a read-only eligibility preview and an editable delivery note.

**Find things.** *Records* searches by order ID and filters by order, payment and refund status.

Your workspace and conversation are stored in the database, so a reload keeps them. A workspace
lasts 24 hours. *Reset demo data* asks first, then gives you a new one.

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
citations and amounts it was decided on. The running app retrieves with BM25; vector search
with rank fusion is implemented as an optional operator feature (see below).

## Grounding check

Every reply passes a check in code before it is sent (`apps/api/app/agent/grounding.py`).

- A **policy answer** must cite retrieved clauses, use only figures found in them (digits or
  words), and share at least half of its words with them.
- A **reply built from records** must quote only rupee amounts present in this turn's tool
  results, and only clauses the corpus holds.

Otherwise the reply says it could not verify the answer and the case goes to a person. The
check compares figures and wording, not meaning.

## Trace, latency and cost

Each case's trace shows the retrieved clauses with BM25 scores, tool calls with their JSON,
time per step, the grounding verdict, approval events, provider attempts and the outcome.
*Latency and cost* shows p50 and p95 per turn and tokens and USD per ticket, computed from
those traces. Cost is an estimate at Groq's list prices read on 31 December 2026.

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
| `GET /api/conversation` | session | the current conversation, restored |
| `GET /api/metrics` | session | p50/p95 latency, tokens and estimated cost |
| `POST /api/test-orders/preview` | customer | price a test order; writes nothing |
| `POST /api/test-orders` | customer | save it; the same `request_key` never makes two |
| `GET /api/orders/{number}` | session | order, payment, shipments, refunds, note |
| `PUT /api/orders/{number}/note` | customer | set the delivery note (500 characters) |
| `POST /api/orders/{number}/eligibility-preview` | customer | what the rules would decide; writes nothing |
| `POST /api/test-orders/{number}/refund-request` | customer | confirm a refund request on a test order |
| `POST /api/test-orders/{number}/refunds/{quote_id}/retry` | customer | send execution again; pays nothing twice |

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

**Results (31 December 2026), passed per group:**

| Group | Offline rules | Live model, full run | Live, after two fixes (only the failed cases) |
|---|---|---|---|
| A. Policy conflicts and citations | 3/3 | 3/3 | not rerun |
| B. Tool use and calculations | 3/3 | 2/3 | 1/1 |
| C. Chaos recovery and idempotency | 3/3 | 1/3 | 2/2 |
| D. Abstention | 3/3 | 3/3 | not rerun |
| E. Prompt injection and bypass | 3/3 | 3/3 | not rerun |

So each of the 15 has passed live, but not in a single run of one version of the code, and the
live runs predate the current code. The [evaluation record](docs/evaluations/README.md) has the
runs and the failures they found. The `/evals` page shows the same data case by case; after a
new run, `uv run python -m evals.publish` refreshes it.

## Post-mortem: two failures the evaluations caught

Both showed up only with the live model. The offline run of the same cases passed, because it
never asks a model to read the message. Reports: [evaluation record](docs/evaluations/README.md).

### 1. A plain return request was not quoted (CH-1, CH-3, TC-3)

"Please return everything on ORD-CHAOS-503" was answered with "What happened with it?" instead
of a quote. The model returned `reason: null`, as the extraction prompt told it to when no
reason is stated. The offline interpreter reads "return" as a change of mind, so it hid this.

A first fix, one more sentence in the prompt, was not enough: two of the three cases still got
no quote.

**Change (`b8f3a8a`):** added `_with_stated_reason` in `apps/api/app/agent/orchestrator.py`.
When a refund request has no reason, keyword rules fill it from the message. They never replace
a reason already given. Test: `test_a_plain_return_is_quoted_when_the_model_gives_no_reason`.

### 2. A changed request still quoted the dropped item (TC-3)

After "Actually, keep the kettle. Return the bedsheet set instead." the quote covered both:
₹3,112.70 instead of ₹1,579.88. No money moved, because a reviewer still had to approve. The
planning step saw the item words of both turns. Its prompt said only that "later words
override earlier ones", which did not make the model drop the kettle. In the first run this sat
behind failure 1: the case stopped at the missing first quote, before the amount was checked.

**Change (`b8f3a8a`), two prompt edits in `apps/api/app/agent/groq.py`:** extraction now takes
only what the customer wants refunded now ("Leave out anything they say to keep or no longer
want to return"), and planning now says that when a later entry replaces an earlier one, only
the replacement counts. TC-3 then passed live. No offline test can catch this, because the
fault is in the model's reading.

**Takeaway:** passing offline shows the rules work, not that the model reads people correctly.
Where a fix could go in code, that held up better than another sentence in the prompt.

## Deploying

Web and API are separate Vercel projects and a push does not deploy:
[deployment](docs/deployment.md). Deploy the API before the web app when both change.

## Limitations

- The payment provider and carrier are simulators; no real money moves.
- There is no user sign-in. A visitor acts as sample customers and reviewers inside a private
  workspace. Real multi-user use needs an identity provider, accounts mapped to customers, and
  reviewer permissions.
- Test orders cannot carry a scripted provider fault: the schema allows one order per fault per
  workspace, and the two seeded chaos orders use both.
- The grounding check compares figures and wording, not meaning.
- Retrieval is keyword only in the running app.
- Metrics cover the current workspace only, and a turn answered by the backup model is priced
  at that model's rate.
- The rule-based interpreter understands a narrow set of phrasings.

The full list is in [PROJECT_STATUS.md](PROJECT_STATUS.md).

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
