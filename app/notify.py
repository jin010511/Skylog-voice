"""Outbound SMS to the duty mechanic (or the operator's phone).

With Twilio credentials the message is sent through the REST API. Without
them the message is persisted as `dry_run`, which is what CI and the offline
demo use - the call flow is identical either way.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import httpx

from .config import Settings
from .store import Store

log = logging.getLogger(__name__)


class Notifier:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        client: httpx.AsyncClient | None = None,
    ):
        self.settings = settings
        self.store = store
        self._client = client

    @property
    def live(self) -> bool:
        return bool(
            self.settings.twilio_account_sid
            and self.settings.twilio_auth_token
            and self.settings.twilio_from_number
        )

    async def send(
        self, session_id: str, to_number: str, body: str
    ) -> dict[str, Any]:
        if not self.live:
            self.store.add_notification(session_id, to_number, body, "dry_run")
            log.info("SMS dry-run to %s: %s", to_number, body)
            return {"status": "dry_run", "to": to_number, "sid": None}

        url = (
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{self.settings.twilio_account_sid}/Messages.json"
        )
        auth = base64.b64encode(
            f"{self.settings.twilio_account_sid}:{self.settings.twilio_auth_token}".encode()
        ).decode()
        payload = {
            "To": to_number,
            "From": self.settings.twilio_from_number,
            "Body": body[:1500],
        }
        client = self._client or httpx.AsyncClient(timeout=8.0)
        try:
            response = await client.post(
                url, data=payload, headers={"Authorization": f"Basic {auth}"}
            )
            response.raise_for_status()
            data = response.json()
            self.store.add_notification(
                session_id, to_number, body, "sent", data.get("sid")
            )
            return {"status": "sent", "to": to_number, "sid": data.get("sid")}
        except Exception as exc:  # network or provider error
            log.warning("SMS failed: %s", exc)
            self.store.add_notification(session_id, to_number, body, "failed")
            return {"status": "failed", "to": to_number, "sid": None, "error": str(exc)}
        finally:
            if self._client is None:
                await client.aclose()
