"""Twilio request signature validation.

Twilio signs every webhook (and the Conversation Relay WebSocket handshake)
with `X-Twilio-Signature`: base64(HMAC-SHA1(auth_token, url + sorted params)).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Mapping
from urllib.parse import urlencode


def compute_signature(auth_token: str, url: str, params: Mapping[str, str] | None = None) -> str:
    payload = url
    if params:
        for key in sorted(params):
            payload += key + (params[key] or "")
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def verify_signature(
    auth_token: str | None,
    signature: str | None,
    url: str,
    params: Mapping[str, str] | None = None,
    *,
    enabled: bool = True,
) -> bool:
    """Constant-time comparison; disabled validation always passes."""
    if not enabled or not auth_token:
        return True
    if not signature:
        return False
    expected = compute_signature(auth_token, url, params)
    return hmac.compare_digest(expected, signature)


def ws_signature_url(public_base_url: str) -> str:
    """The URL Twilio signs when opening the Conversation Relay socket."""
    base = public_base_url.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/ws"
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):] + "/ws"
    return base + "/ws"


def params_from_form(form: Mapping[str, str]) -> dict[str, str]:
    # Starlette's FormData is compatible with Mapping; keep a plain copy so the
    # HMAC input ordering is stable.
    return {str(k): str(v) for k, v in form.items()}
