# Project status

Branch `phase-1-data-foundation`. Not merged into `main`, not pushed, not deployed.

## Milestones

| | Scope | State |
|---|---|---|
| M1 | Database, deterministic policy engine, three tools | Done |
| M2 | Agent and multi-turn complaint resolution | Done, including live Groq |
| M3 | Approval, capability, execution, idempotency | Done |
| M4 | Chaos mode, reconciliation, audit trail | Done |
| M5 | HTTP API, dashboard, execution trace | Done |
| M6 | Evaluations, deployment, demonstration | Evaluations and local demo done. **Public deployment not done** |

## Verified

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 315 passed, 0 failed |
| Lint, format, types (`ruff`, `mypy --strict`) | clean |
| Evaluations, offline interpreter | mandatory 15/15, data checks 5/5 |
| Evaluations, live model | each of 15 passed, not in a single run: [record](docs/evaluations/README.md) |
| Web lint, typecheck, unit tests, build | pass (6 unit tests) |
| Browser, offline: both chaos scenarios, injection preset, approval popup | pass |
| Browser, live model: complaint, missing order number, approval, refund | pass |
| Fresh clone of `b8f3a8a`, `docker compose up`, offline browser flows | pass |
| `/healthz`, `/readyz` (local servers) | ok, ready |
| Secrets: gitleaks (30 commits); Groq key searched for in files, history, web bundle, logs | none found |

Damage-claim evidence and assessment are covered by tests, not clicked through in a browser.

The full suite last ran before the later backend changes (tool-call limit, clause endpoint,
quote in chat replies, session state in the config). After them: lint and types clean, 22
agent, API and health tests passed, offline evaluations 15/15 and 5/5.

The web app now has `/`, `/app` and `/ledger`. Checked in headless Edge: live complaint to
executed refund, both chaos scenarios, three injection presets with no refund created,
conversation kept across pages, recovery when the API starts late, no sideways scrolling at
390 px, reduced motion, and no console errors. The live-model journey ran before the last
display and session fixes; the others ran after them. Not done: a screen-reader or
real-device check.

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

The 15 cases run the real agent, approval and execution code and assert database state.
Their runners were written after the features, by the same author. The offline results show
the money and safety rules hold on these scenarios. The live results cover one scripted
phrasing per case, so they are not a measure of how well the model understands customers.

## Blockers for deployment

Needs the owner: a GitHub repository and push approval, Neon, Render and Vercel accounts, and
the Groq API key set in the host. Steps: [docs/deployment.md](docs/deployment.md) (untested against
those services).

## Known limitations

- The Groq key in use allows about 100 requests a day and 8,000 tokens a minute. A complaint
  takes about 4 requests. After that the app answers with the rule-based interpreter and says
  so in the reply.
- The offline interpreter recognises a narrow set of phrasings.
- The running app retrieves policies with BM25 only; vector search with rank fusion is built
  but optional and not enabled.
- Latency and token counts are recorded per turn; cost in money is not computed.
- The payment provider and carrier are simulators.
- A severe-delay refund does not cancel the dispatched shipment, although POL-02-2.2 treats it
  as a cancellation. No seeded order qualifies with the demo's business date.
- A transaction handed to manual review has no screen to close it.
- Someone who forges client addresses can exhaust the shared rate limit and block others.
- Damage evidence is a text description; no images are stored or analysed.
- Retrieval recall was tuned on the queries used to measure it.
- Rate limits are in memory, so one API instance. Demo workspaces expire but are not purged.
- No seeded order is both returnable and above the senior-approval limit, so that path is not
  exercised end to end.
- Some seeded records are unrealistic (for example refunds dated before delivery), two
  contradictions in the policy corpus are undeclared, and some cross-workspace foreign keys
  are missing.
- A database created before the current roles needs the upgrade steps in the README.
