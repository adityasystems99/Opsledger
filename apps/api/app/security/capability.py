"""A signed permission to execute one approved quote, once.

Minted when a reviewer approves, kept on the server, checked when execution claims it. It
binds the workspace, quote, hash, amount and reviewer; the approval row makes it single-use.
It guards against an altered row or a code path without the key, not against someone who
controls the server.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from typing import Any

TTL_SECONDS = 300
# Tokens are used as soon as they are minted, so a per-process key is enough when
# CAPABILITY_SECRET is not configured.
_KEY = os.environ.get("CAPABILITY_SECRET", "").encode() or secrets.token_bytes(32)


class CapabilityError(Exception):
    """The token is forged, altered, expired or already used."""


def _sign(body: str) -> str:
    return hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()


def mint(claims: dict[str, str], *, now: float | None = None) -> str:
    issued = int(time.time() if now is None else now)
    payload = {**claims, "jti": uuid.uuid4().hex, "iat": issued, "exp": issued + TTL_SECONDS}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    body = base64.urlsafe_b64encode(raw.encode()).decode()
    return f"{body}.{_sign(body)}"


def verify(token: str, *, now: float | None = None) -> dict[str, Any]:
    body, _, signature = token.partition(".")
    if not signature or not hmac.compare_digest(_sign(body), signature):
        raise CapabilityError("capability signature does not match")
    payload: dict[str, Any] = json.loads(base64.urlsafe_b64decode(body))
    if (time.time() if now is None else now) >= payload["exp"]:
        raise CapabilityError("capability has expired")
    return payload
