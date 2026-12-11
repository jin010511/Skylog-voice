"""Outbound call trigger used by the judging link (`POST /call`).

With Twilio credentials this creates a real call to the number a judge enters.
Without them it returns a dry-run payload describing exactly what would be
dialled - never a fake "call placed" claim.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx

from .config import Settings


async def place_outbound_call(
    settings: Settings,
    to_number: str,
    tail: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    twiml_url = f"{settings.public_base_url.rstrip('/')}/twiml/outbound"
    if tail:
        twiml_url += f"?tail={tail}"

    live = bool(settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number)
    if not live:
        return {
            "status": "dry_run",
            "to": to_number,
            "from": None,
            "twiml_url": twiml_url,
            "detail": "Twilio credentials are not configured; no call was placed.",
        }

    url = (
        "https://api.twilio.com/2010-04-01/Accounts/"
        f"{settings.twilio_account_sid}/Calls.json"
    )
    auth = base64.b64encode(
        f"{settings.twilio_account_sid}:{settings.twilio_auth_token}".encode()
    ).decode()
    payload = {"To": to_number, "From": settings.twilio_from_number, "Url": twiml_url}
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=10.0)
    try:
        response = await client.post(
            url, data=payload, headers={"Authorization": f"Basic {auth}"}
        )
        response.raise_for_status()
        data = response.json()
        return {
            "status": "queued",
            "to": to_number,
            "from": settings.twilio_from_number,
            "call_sid": data.get("sid"),
            "twiml_url": twiml_url,
        }
    except Exception as exc:
        return {
            "status": "failed",
            "to": to_number,
            "error": str(exc),
            "twiml_url": twiml_url,
        }
    finally:
        if own_client:
            await client.aclose()
