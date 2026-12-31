"""Demo sessions. A signed, HttpOnly cookie fixes the workspace, role and account.

This is a public demo of one private, synthetic workspace per visitor: the visitor may act
as a customer or as the reviewer of their own workspace. What matters is that each request
carries exactly one role, the server enforces it, and the agent (which only ever runs for a
customer) has no route to a reviewer action.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock

from fastapi import HTTPException, Request, Response

COOKIE = "opsledger_session"
CSRF_HEADER = "x-opsledger"
TTL_SECONDS = 24 * 3600


@dataclass(frozen=True)
class Viewer:
    workspace_id: uuid.UUID
    role: str  # CUSTOMER or REVIEWER
    account_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    senior: bool = False


class Sessions:
    def __init__(self, secret: str | None, *, secure: bool) -> None:
        self._key = secret.encode() if secret else secrets.token_bytes(32)
        self._secure = secure

    def _sign(self, body: str) -> str:
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()

    def issue(self, response: Response, viewer: Viewer) -> None:
        payload = {
            "w": str(viewer.workspace_id),
            "r": viewer.role,
            "a": str(viewer.account_id) if viewer.account_id else None,
            "s": str(viewer.session_id) if viewer.session_id else None,
            "x": viewer.senior,
            "e": int(time.time()) + TTL_SECONDS,
        }
        body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
        response.set_cookie(
            COOKIE, f"{body}.{self._sign(body)}", max_age=TTL_SECONDS, httponly=True,
            samesite="strict", secure=self._secure, path="/",
        )  # fmt: skip

    def read(self, request: Request) -> Viewer | None:
        body, _, signature = request.cookies.get(COOKIE, "").partition(".")
        if not signature or not hmac.compare_digest(self._sign(body), signature):
            return None
        data = json.loads(base64.urlsafe_b64decode(body))
        if data["e"] < time.time():
            return None
        return Viewer(
            workspace_id=uuid.UUID(data["w"]),
            role=data["r"],
            account_id=uuid.UUID(data["a"]) if data["a"] else None,
            session_id=uuid.UUID(data["s"]) if data["s"] else None,
            senior=data["x"],
        )


def require_csrf(request: Request) -> None:
    """A custom header cannot be sent cross-origin without a preflight, which is not allowed."""
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "missing request header")


class RateLimiter:
    """Per-client sliding window, in memory: the demo runs one instance."""

    def __init__(self, proxy_hops: int = 1) -> None:
        self._hops = max(1, proxy_hops)
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, request: Request, bucket: str, limit: int, window: int = 60) -> None:
        """``limit`` per client, and ten times that for everyone together: the client address
        comes from a header that a caller who skips the front proxy can forge."""
        # Each proxy appends the address it saw, so only the last `hops` entries are ours.
        seen = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p]
        client = seen[-min(self._hops, len(seen))] if seen else ""
        client = client or (request.client.host if request.client else "unknown")
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:  # forged addresses must not grow memory for ever
                self._hits.clear()
            buckets = [(self._hits[(client, bucket)], limit),
                       (self._hits[("*", bucket)], limit * 10)]  # fmt: skip
            for hits, allowed in buckets:
                while hits and now - hits[0] > window:
                    hits.popleft()
                if len(hits) >= allowed:
                    raise HTTPException(429, "too many requests; wait a minute")
            for hits, _ in buckets:
                hits.append(now)
