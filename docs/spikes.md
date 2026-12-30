# Phase 0 spikes

## 1. Does a local embedding model fit on a 512 MB instance?

**Answer: yes, with about 220 MB to spare.** Measured 2026-12-30 on a Windows 11 laptop with Docker, one run per setting. The container held the real API image plus `fastembed` 0.10.0 with `BAAI/bge-small-en-v1.5` (384 dimensions), limited to 512 MB with no swap.

| Measure | 1 CPU | 0.1 CPU (Render free tier's limit) |
|---|---|---|
| Resident memory, API only | 53.6 MB | 54.0 MB |
| Resident memory, model loaded and used | 289.6 MB | 289.9 MB |
| Import and load model | 3.7 s | 13.5 s |
| Embed 100 clauses | 5.2 s | 52.4 s |
| Embed one query, median | 15.6 ms | 195.8 ms |

**Consequences**

- Clause embeddings are computed at seed time and stored in PostgreSQL. Computing them at startup would add about a minute to every cold start.
- The measurement shows local model feasibility only. The current Docker API does not load an embedder or expose retrieval; vector search is an optional operator capability, not deployment-ready hybrid retrieval.

**Limits of this result.** Docker's CPU limit only approximates Render's hardware, and no concurrent requests were made. Repeat the check on the real instance.

Reproduce from the repository root in Git Bash:

```bash
docker compose build api
docker build -t opsledger-embed-spike -f spikes/embedding_memory/Dockerfile apps/api
docker run --rm -i --memory=512m --memory-swap=512m --cpus=0.1 \
  -e DATABASE_URL=postgresql://unused opsledger-embed-spike < spikes/embedding_memory/measure.py
```

## 2. Does Groq behave as the design assumes?

**Not run yet: no API key is available.** The script makes three requests and checks:

1. `gpt-oss-120b` returns a correct tool call.
2. `gpt-oss-20b` follows a strict JSON schema.
3. What happens when tools and a strict schema are sent together.

It also prints the account's actual rate limits, which settles the open question in risk R1.

Put the key in `.env` at the repository root, then:

```bash
cd apps/api
uv run --env-file ../../.env python ../../spikes/groq_contract/check.py
```
