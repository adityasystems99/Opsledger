# Deployment

**Status: not deployed.** The API and database go to Render, the web app to Vercel. The free
tiers of both are enough. These steps have not yet been run on either service.

## What only the project owner can do

1. Have a Render account and a Vercel account.
2. Have a Groq API key, if live language understanding is wanted. Without one a built-in
   rule-based interpreter answers, and the page says so.

## 1. API and database (Render)

Open <https://render.com/deploy?repo=https://github.com/adityasystems99/Opsledger>. Render
reads `render.yaml` from `main`. Enter `GROQ_API_KEY` when asked, then apply.

That creates a free PostgreSQL 17 database and the API. At every start,
`python -m app.bootstrap` creates the two database roles if they are missing, applies
migrations, loads the policies and synthetic data, and starts the API. The API process
receives the runtime role only; the owner connection string is removed before it starts.

Check that `https://<api>.onrender.com/readyz` returns `ready`.

## 2. Web (Vercel)

Import the repository with root directory `apps/web` and set the build-time variable
`API_ORIGIN=https://<api>.onrender.com`. Deploy a preview first. The browser only talks to
the Vercel origin, so there is no CORS to configure.

Once the project is linked to GitHub, a push to `main` deploys production on both services.

## Verify the live app

Open the Vercel URL, choose *Open live platform*, start a demo, and run these presets through
to the end: the kettle return (approve it), both chaos scenarios, one injection test and one
unanswerable question. The reviewer view must show "6 checks pass". Only then call it
deployed.

## Limits of the free setup

- The API sleeps after 15 minutes without traffic; the next request takes about a minute.
- **The free Render database expires 30 days after it is created** and is deleted 14 days
  later. To keep it longer, use another PostgreSQL with pgvector (for example Neon) and set
  `DATABASE_OWNER_URL` to its owner connection string.
- Run one API instance: rate limits are held in memory.
- Every demo session creates a private copy of the data (about 400 KB). Copies expire after
  24 hours but are not purged, because the runtime role cannot delete audit history. The API
  refuses new sessions above 200 live or 800 total (`MAX_LIVE_WORKSPACES`,
  `MAX_DEMO_WORKSPACES`); at that point recreate the database.
