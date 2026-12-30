"""Check the Groq behaviour the architecture depends on. Makes 3 API requests.

From apps/api:  uv run --env-file ../../.env python ../../spikes/groq_contract/check.py
Prints statuses and rate-limit headers. Never prints the key.
"""

import json
import os
import sys
from typing import Any

import httpx2

URL = "https://api.groq.com/openai/v1/chat/completions"
PLANNER = "openai/gpt-oss-120b"
EXTRACTOR = "openai/gpt-oss-20b"

ORDER_SCHEMA = {
    "type": "object",
    "properties": {"order_id": {"type": "string"}},
    "required": ["order_id"],
    "additionalProperties": False,
}
TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_order",
        "description": "Look up one order by its ID.",
        "parameters": ORDER_SCHEMA,
    },
}
RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "intent", "strict": True, "schema": ORDER_SCHEMA},
}
MESSAGES = [{"role": "user", "content": "What is the status of order ORD-1001?"}]


def call(client: httpx2.Client, model: str, **extra: Any) -> httpx2.Response:
    body = {"model": model, "messages": MESSAGES, "temperature": 0, **extra}
    return client.post(URL, json=body)


def limits(response: httpx2.Response) -> dict[str, str]:
    return {k: v for k, v in response.headers.items() if k.startswith("x-ratelimit-limit")}


def main() -> int:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        print("GROQ_API_KEY is not set. Nothing was checked.", file=sys.stderr)
        return 2

    ok = True
    with httpx2.Client(headers={"Authorization": f"Bearer {key}"}, timeout=30) as client:
        r = call(client, PLANNER, tools=[TOOL], tool_choice="auto")
        calls = r.json()["choices"][0]["message"].get("tool_calls") if r.is_success else None
        passed = bool(calls) and json.loads(calls[0]["function"]["arguments"]) == {
            "order_id": "ORD-1001"
        }
        ok &= passed
        print(f"tool call on {PLANNER}: http={r.status_code} passed={passed} limits={limits(r)}")

        r = call(client, EXTRACTOR, response_format=RESPONSE_FORMAT)
        content = r.json()["choices"][0]["message"]["content"] if r.is_success else "{}"
        passed = json.loads(content) == {"order_id": "ORD-1001"}
        ok &= passed
        print(f"strict schema on {EXTRACTOR}: http={r.status_code} passed={passed}")
        print(f"limits on {EXTRACTOR}: {limits(r)}")

        # The docs say this combination is unsupported. Either answer is a finding, not a failure.
        r = call(client, PLANNER, tools=[TOOL], response_format=RESPONSE_FORMAT)
        print(f"tools and strict schema together: http={r.status_code}")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
