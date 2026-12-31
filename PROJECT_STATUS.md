# Project status

Branch `phase-1-data-foundation`. Not merged into `main`, not pushed, not deployed.

## Milestones

| | Scope | State |
|---|---|---|
| M1 | Database, deterministic policy engine, three tools | Done |
| M2 | Agent and multi-turn complaint resolution | Done. Live Groq calls never exercised |
| M3 | Approval, capability, execution, idempotency | Done |
| M4 | Chaos mode, reconciliation, audit trail | Done |
| M5 | HTTP API, dashboard, execution trace | Done |
| M6 | Evaluations, deployment, demonstration | Evaluations and local demo done. **Public deployment not done** |

## Verified

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 311 passed (about 5 minutes) |
| Lint, format, types (`ruff`, `mypy --strict`) | clean |
| `python -m evals.run` (offline interpreter) | mandatory 15/15, data checks 5/5 |
| Web lint, typecheck, unit tests, build | pass (6 unit tests) |
| Fresh clone, `docker compose up`, browser flow in headless Edge | pass: chaos preset, approval, execution, integrity, trace |
| Secret scan of git history (gitleaks) | 27 commits, no leaks |

The browser, fresh-clone and secret checks ran before the review fixes below; tests and
evaluations ran after them.

The browser flow covered the 503 scenario. The lost-reply scenario, damage-claim evidence
and injection presets are covered by tests and evaluations, not clicked through in a browser.

## Security review

One independent review of the money and access paths reported six defects. All are fixed:

- A severe-delay refund could pay the same line twice (not reachable with the seeded dates).
- An approval could be stranded if the process failed before executing it.
- Anonymous session creation could fill the database; demo workspaces are now capped.
- A forged address header bypassed rate limits; there is now also a limit across all clients.
- Request bodies were unbounded; they are now limited to 16 KB.
- One failing transaction could stop reconciliation for all others.

It reported no way to move money without approval and no cross-customer access.

## What the evaluation result does and does not show

The 15 cases run the real agent, approval and execution code and assert database state. They
use the rule-based interpreter, and their runners were written after the features, by the
same author. They show the safety and money rules hold on these scenarios; they say nothing
about how well a language model understands customers. `python -m evals.run --live` has not
been run.

## Blockers for deployment

Needs the owner: a GitHub repository and push approval, Neon, Render and Vercel accounts, and
optionally a Groq API key. Steps: [docs/deployment.md](docs/deployment.md) (untested against
those services).

## Known limitations

- The Groq integration is tested against a mock only; model name and parameters are unverified.
- The offline interpreter recognises a narrow set of phrasings.
- The payment provider and carrier are simulators.
- A severe-delay refund does not cancel the dispatched shipment, although POL-02-2.2 treats it
  as a cancellation. No seeded order qualifies with the demo's business date.
- A transaction handed to manual review has no screen to close it.
- Someone who forges client addresses can exhaust the shared rate limit and block others.
- Damage evidence is a text description; no images are stored or analysed.
- Retrieval is keyword (BM25). Vector search is optional and not in the Docker image.
  Recall was tuned on the queries used to measure it.
- Rate limits are in memory, so one API instance. Demo workspaces expire but are not purged.
- No seeded order is both returnable and above the senior-approval limit, so that path is not
  exercised end to end.
- Some seeded records are unrealistic (for example refunds dated before delivery), two
  contradictions in the policy corpus are undeclared, and some cross-workspace foreign keys
  are missing.
- A database created before the current roles needs the upgrade steps in the README.
