# Project status

The product completion work below (M7) was merged into `main` (`e69b798`) and released on
31 December 2026 to the live demo (<https://opsledger-blond-nine.vercel.app>,
[deployment](docs/deployment.md)): API first, then web. No database migration was needed.

## Milestones

| | Scope | State |
|---|---|---|
| M1 | Database, deterministic policy engine, three tools | Done |
| M2 | Agent and multi-turn complaint resolution | Done, including live Groq |
| M3 | Approval, capability, execution, idempotency | Done |
| M4 | Chaos mode, reconciliation, audit trail | Done |
| M5 | HTTP API, dashboard, execution trace | Done |
| M6 | Evaluations, deployment, demonstration | Done: deployed on Vercel with a Neon database |
| M7 | Product completion (31 December 2026) | Done and released |

## Completed in M7

- `/test-order`: create a synthetic order, preview the decision with its clauses, confirm,
  approve, and see succeeded, pending reconciliation or failed; safe retry.
- Order details with payment, shipments, refunds, eligibility preview and an editable
  delivery note.
- Chat restored from the server; order filters; confirmation before reset.
- Grounding check on every reply; step times, retrieval scores, latency, tokens and cost.
- `/evals` with the recorded results; direct dependencies pinned. No database migrations.

## Verified

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 346 passed in the full run; 1 test added afterwards passed on its own |
| Lint, format, types (`ruff`, `mypy --strict`) | clean |
| Evaluations, offline interpreter, on `0b052eb` | mandatory 15/15, data checks 5/5 |
| Evaluations, live model | each of 15 passed on earlier code, not in a single run: [record](docs/evaluations/README.md) |
| Grounding check with the live model | 3 policy questions answered with citations and passed |
| Web lint, typecheck, unit tests, build | pass (50 unit tests) |
| Browser (headless Chrome, local, offline interpreter) | see below |
| Secrets: gitleaks (full history); built web bundle searched | none found |
| CI on `main` at `e69b798` (api, web, image, secrets) | pass |
| Live site after release: test order, approval, refund, safe retry, lost reply reconciled, delivery note, filters, chat restore, reset cancelled, 390 px, no console errors | pass, one payment per refund |
| Live site access: no session 401, no CSRF header 403, another visitor's order 404 | pass |

Clicked through in the browser: test order to succeeded refund with one payment; retry still one
payment; note saved and still there on reopening; reload keeps the step; lost reply shown as
pending, then reconciled with one payment; chat restored after reload; filters and Clear; reset
cancelled and confirmed; no console errors; no sideways scrolling at 390 px and 360 px.

Damage-claim evidence and assessment are covered by tests, not clicked through in a browser.

## Not verified

- The full evaluation suite has not been run with the live model on this branch.
- No screen-reader or real-device check.
- No human security review of the new routes. A read-only automated review of the release
  (authorization, money safety, deployability) found no blockers.

## Remaining

1. Fix: after choosing a chaos order, a decision preview clicked within about a second can be
   discarded by a redraw; clicking again works.
2. Fix: a cash-on-delivery test order that is not yet delivered still records a captured payment.
3. Write the post-mortem section of the README (to be written by the author).
4. Set the GitHub description and topics, and pin the repository.

## Security review

One independent review of the money and access paths (before M7) reported six defects. All are
fixed:

- A severe-delay refund could pay the same line twice (not reachable with the seeded dates).
- An approval could be stranded if the process failed before executing it.
- Anonymous session creation could fill the database; demo workspaces are now capped.
- A forged address header bypassed rate limits; there is now also a limit across all clients.
- Request bodies were unbounded; they are now limited to 16 KB.
- One failing transaction could stop reconciliation for all others.

It reported no way to move money without approval and no cross-customer access.

## What the evaluation result does and does not show

The 15 cases run the real agent, approval and execution code and assert database state.
Their runners were written after the features, by the same author. The offline results show
the money and safety rules hold on these scenarios. The live results cover one scripted
phrasing per case, so they are not a measure of how well the model understands customers.

## Hosting

Vercel (web and API) and Neon (database), all on free plans: see
[docs/deployment.md](docs/deployment.md) for the set-up and its limits.

## Known limitations

- The Groq key in use allows about 100 requests a day per model and 8,000 tokens a minute. A
  complaint takes about 4 requests. When the first model is out, a backup model answers; when
  both are, the rule-based interpreter answers and the reply says so.
- The offline interpreter recognises a narrow set of phrasings.
- There is no user sign-in: a visitor acts as sample customers and reviewers inside a private
  workspace.
- The grounding check compares figures and wording, not meaning.
- Cost is an estimate from list prices read on 31 December 2026.
- Test orders cannot carry a scripted provider fault; only the two seeded chaos orders do.
- The running app retrieves policies with BM25 only; vector search with rank fusion is built
  but optional and not enabled.
- The payment provider and carrier are simulators.
- A severe-delay refund does not cancel the dispatched shipment, although POL-02-2.2 treats it
  as a cancellation. No seeded order qualifies with the demo's business date.
- A transaction handed to manual review has no screen to close it.
- Someone who forges client addresses can exhaust the shared rate limit and block others.
- Damage evidence is a text description; no images are stored or analysed.
- Retrieval recall was tuned on the queries used to measure it.
- Rate limits are in memory, so one API instance. Expired demo copies are deleted only when
  the total reaches its cap, and copies holding security events are never deleted.
- No seeded order is both returnable and above the senior-approval limit, so that path is not
  exercised end to end.
- Some seeded records are unrealistic (for example refunds dated before delivery), two
  contradictions in the policy corpus are undeclared, and some cross-workspace foreign keys
  are missing.
- A database created before the current roles needs the upgrade steps in the README.
