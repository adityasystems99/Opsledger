# Deployment

**Live:** <https://opsledger-blond-nine.vercel.app> (deployed 31 December 2026, free plans).

| Part | Where |
|---|---|
| Web (Next.js, `apps/web`) | Vercel project `opsledger` |
| API (FastAPI, `apps/api`) | Vercel project `opsledger-api`, Python runtime, Singapore (`sin1`) |
| Database | Neon PostgreSQL with pgvector, Singapore |

The browser only talks to the web address: `next.config.ts` forwards `/api`, `/healthz` and
`/readyz` to the API, so there is no CORS to configure. Both projects are published with the
Vercel CLI. A push does not deploy: the root `vercel.json` turns automatic builds off, because
the web project is connected to GitHub without a root directory, and such a build replaces the
site with an empty one. To publish from GitHub instead, set that project's root directory to
`apps/web` first, then delete the file.

## Set up from nothing (Vercel and Neon)

1. Create one Vercel project for `apps/api` and one for `apps/web`.
2. Add Neon to the API project from the Vercel Marketplace (free plan), with the variable
   prefix `NEON`. The account owner has to accept Neon's terms.
3. Prepare the database once, from your machine, with Neon's direct (unpooled) owner URL:

   ```bash
   cd apps/api
   DATABASE_OWNER_URL='<unpooled owner url>' \
   MIGRATION_DB_PASSWORD='<new password>' APP_DB_PASSWORD='<another new password>' \
     uv run python -m app.bootstrap --setup-only
   ```

   This creates the two roles, applies the migrations and loads the policies and synthetic
   data. If your DNS cannot resolve the Neon host, add `&hostaddr=<ip>` to the URL.
4. Set these variables on the API project. `DATABASE_URL` is the same URL with the user
   `opsledger_app` and `APP_DB_PASSWORD`. `SESSION_SECRET` and `CAPABILITY_SECRET` are random,
   and both must be set so that every instance agrees. Also `COOKIE_SECURE=true`,
   `PROXY_HOPS=1` and, optionally, `GROQ_API_KEY`, `GROQ_MODEL` and `GROQ_FALLBACK_MODEL`. Never use the owner login as
   `DATABASE_URL`; its one use in the API is the cleanup described under the limits below.
   Neon's Marketplace integration also adds the owner URL to the project as `NEON_...`
   variables, which the app does not read.
5. In `apps/api`, run `npx vercel deploy --prod` and check that `/readyz` returns `ready`.
6. Set `API_ORIGIN` on the web project to the API's address, then run the same command in
   `apps/web`. `API_ORIGIN` is read at build time.

## Alternative: the API on Render

<https://render.com/deploy?repo=https://github.com/adityasystems99/Opsledger> reads
`render.yaml` from `main` and creates a PostgreSQL 17 database and the API, which prepares the
database at every start. Then point `API_ORIGIN` at it. This path has been rehearsed locally,
not run on Render, and Render's free database expires after 30 days.

## Verify the live app

Open the web address, start a demo, and run these scenarios to the end: the kettle return
(approve it), both chaos scenarios, one injection test and the unanswerable question. The
reviewer view must show all six integrity checks passing.

## Limits of the free setup

- The Groq free plan allows about 100 requests a day per model and 8,000 tokens a minute. A
  complaint takes about 4 requests. When `GROQ_MODEL` is out of quota the app uses
  `GROQ_FALLBACK_MODEL` (`openai/gpt-oss-20b` by default); when both are out, the built-in
  rule-based interpreter answers, and the reply says so.
- Neon's free database sleeps after 5 minutes idle, so the next request is slower.
- Vercel's Hobby plan is for non-commercial use.
- Rate limits are held in memory by each API instance, and Vercel may run more than one.
  They do apply per visitor behind the web rewrite (checked on the live site).
- Every demo session creates a private copy of the data (about 400 KB). Copies expire after
  24 hours. When the total reaches `MAX_DEMO_WORKSPACES` (800), the API deletes the oldest
  expired copies, using `MAINTENANCE_DATABASE_URL` (the schema-owner login, which the
  everyday runtime role is not). Their audit events are kept, and so is any copy that recorded
  a security event. Without that variable nothing is deleted and new sessions are refused.
  At most 200 copies may be live at once (`MAX_LIVE_WORKSPACES`).
- Open pages stop refreshing when the tab is hidden or left alone for 10 minutes, so the
  database can sleep and stays within Neon's monthly free allowance.
