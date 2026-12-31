# Deployment

**Status: not deployed.** Nothing has been pushed or published, and no hosted account has
been used. These are the steps for the intended free-tier setup: Neon (PostgreSQL), Render
(API) and Vercel (web). They have not been run against those services, so expect to adjust
them on the first attempt.

## What is needed from the project owner

1. A GitHub repository to push this branch to.
2. Accounts on Neon, Render and Vercel.
3. A Groq API key, if live language understanding is wanted.

## 1. Database (Neon)

Run as the Neon owner role in its SQL editor, with two new strong passwords:

```sql
CREATE ROLE opsledger_migrator LOGIN PASSWORD '<migration password>';
CREATE ROLE opsledger_app LOGIN PASSWORD '<app password>';
CREATE EXTENSION IF NOT EXISTS vector;
GRANT opsledger_migrator TO CURRENT_USER;
ALTER SCHEMA public OWNER TO opsledger_migrator;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE neondb TO opsledger_migrator, opsledger_app;
```

Then, from `apps/api` on your own machine, with both URLs set in the shell (use the direct,
not the pooled, connection strings):

```bash
export DATABASE_URL='postgresql://opsledger_app:<app password>@<host>/neondb?sslmode=require'
export MIGRATION_DATABASE_URL='postgresql://opsledger_migrator:<migration password>@<host>/neondb?sslmode=require'
uv run python -m app.cli setup
```

Repeat that command after any change that adds a migration.

## 2. API (Render)

Create a Blueprint from the repository; Render reads `render.yaml`. Enter `DATABASE_URL`
(the `opsledger_app` one) and `GROQ_API_KEY` when asked. Check
`https://<api>.onrender.com/readyz` returns `ready`.

## 3. Web (Vercel)

Import the repository with root directory `apps/web` and set the build-time variable
`API_ORIGIN=https://<api>.onrender.com`. The browser only talks to the Vercel origin, so
there is no CORS to configure.

## Verify the live app

Open the Vercel URL, choose *Open live platform*, start a demo, and run these presets through to the end: the kettle
return (approve it), both chaos scenarios, one injection test and one unanswerable question.
The reviewer view must show "6 checks pass". Only then call it deployed.

## Limits of the free setup

- The API sleeps when idle; the first request can take about a minute.
- Run one API instance: rate limits are held in memory.
- Every demo session creates a private copy of the data (about 400 KB). Copies expire after
  24 hours but are not purged, because the runtime role cannot delete audit history. The API
  refuses new sessions above 200 live or 800 total (`MAX_LIVE_WORKSPACES`,
  `MAX_DEMO_WORKSPACES`); at that point rebuild the database from the operator machine.
