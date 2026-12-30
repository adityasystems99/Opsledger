"""Memory and latency of the API plus a local embedding model.

Run inside a memory-limited container (see docs/spikes.md). Prints one JSON object.
"""

import json
import statistics
import time
from importlib.metadata import version
from pathlib import Path

CLAUSES = 100  # expected corpus size
QUERIES = 10


def rss_mb() -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return round(int(line.split()[1]) / 1024, 1)
    raise RuntimeError("VmRSS not found")


def cgroup_mb(name: str) -> float:
    return round(int(Path(f"/sys/fs/cgroup/{name}").read_text()) / 1024**2, 1)


result: dict[str, object] = {"fastembed": version("fastembed")}

import app.main  # noqa: E402, F401

result["rss_api_only_mb"] = rss_mb()

start = time.perf_counter()
from fastembed import TextEmbedding  # noqa: E402

model = TextEmbedding("BAAI/bge-small-en-v1.5", threads=1)
result["load_seconds"] = round(time.perf_counter() - start, 2)
result["rss_model_loaded_mb"] = rss_mb()

clause = (
    "Section {n}. Items may be returned within {n} days of delivery when they are unused and in "
    "their original packaging. Refunds are issued to the original payment method after inspection, "
    "less any shipping charge, unless the seller is at fault. Exceptions are listed in the annex."
)
start = time.perf_counter()
vectors = list(model.embed([clause.format(n=n) for n in range(CLAUSES)], batch_size=8))
result["embed_corpus_seconds"] = round(time.perf_counter() - start, 2)
result["dimensions"] = len(vectors[0])

latencies = []
for n in range(QUERIES):
    start = time.perf_counter()
    list(model.query_embed(f"Can I return headphones {n} days after delivery?"))
    latencies.append((time.perf_counter() - start) * 1000)
result["query_ms_median"] = round(statistics.median(latencies), 1)
result["query_ms_max"] = round(max(latencies), 1)

result["rss_final_mb"] = rss_mb()
result["cgroup_peak_mb"] = cgroup_mb("memory.peak")
result["cgroup_limit_mb"] = cgroup_mb("memory.max")
print(json.dumps(result, indent=2))
