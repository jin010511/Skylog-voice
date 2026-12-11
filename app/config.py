"""Runtime configuration for SkyLog Voice.

Every value can be supplied through environment variables so the same image
runs locally (offline scripted policy) and in the hackathon deployment
(Twilio + a hosted LLM).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Mapping
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_float(value: str | None, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def _as_int(value: str | None, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable settings object shared by the HTTP and WebSocket layers."""

    app_name: str = "SkyLog Voice"
    public_base_url: str = "http://localhost:8000"

    # Twilio wiring -----------------------------------------------------
    validate_signatures: bool = False
    twilio_auth_token: str | None = None
    twilio_account_sid: str | None = None
    twilio_from_number: str | None = None
    duty_phone: str = "+14155550100"

    # Conversation Relay voice configuration ----------------------------
    tts_provider: str = "ElevenLabs"
    voice: str = "UgBBYS2sOqTuMpoF3BR0"
    transcription_provider: str = "Deepgram"
    language: str = "en-US"

    # LLM orchestration --------------------------------------------------
    llm_mode: str = "offline"  # offline | openai | anthropic | gemini
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_timeout_s: float = 2.5
    llm_max_rounds: int = 6

    # Conversational safety nets ----------------------------------------
    silence_timeout_s: float = 8.0
    silence_max_prompts: int = 2

    # Storage ------------------------------------------------------------
    store_path: Path = PROJECT_ROOT / "var" / "skylog.db"
    data_dir: Path = PROJECT_ROOT / "data"

    @property
    def ws_url(self) -> str:
        parsed = urlparse(self.public_base_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        host = parsed.netloc or "localhost:8000"
        return f"{scheme}://{host}/ws"

    @property
    def action_url(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/twiml/action"

    @property
    def status_url(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/twiml/status"

    def with_overrides(self, **kwargs: object) -> "Settings":
        """Return a copy; used by tests to tweak one field at a time."""
        return replace(self, **kwargs)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env
        return cls(
            app_name=e.get("APP_NAME", cls.app_name),
            public_base_url=e.get("PUBLIC_BASE_URL", cls.public_base_url).rstrip("/"),
            validate_signatures=_as_bool(e.get("VALIDATE_SIGNATURES"), cls.validate_signatures),
            twilio_auth_token=e.get("TWILIO_AUTH_TOKEN") or None,
            twilio_account_sid=e.get("TWILIO_ACCOUNT_SID") or None,
            twilio_from_number=e.get("TWILIO_FROM_NUMBER") or None,
            duty_phone=e.get("DUTY_PHONE", cls.duty_phone),
            tts_provider=e.get("TTS_PROVIDER", cls.tts_provider),
            voice=e.get("TTS_VOICE", cls.voice),
            transcription_provider=e.get("TRANSCRIPTION_PROVIDER", cls.transcription_provider),
            language=e.get("VOICE_LANGUAGE", cls.language),
            llm_mode=e.get("LLM_MODE", cls.llm_mode).lower(),
            llm_model=e.get("LLM_MODEL", cls.llm_model),
            llm_api_key=e.get("LLM_API_KEY") or e.get("OPENAI_API_KEY") or e.get("ANTHROPIC_API_KEY") or None,
            llm_base_url=e.get("LLM_BASE_URL") or None,
            llm_timeout_s=_as_float(e.get("LLM_TIMEOUT_S"), cls.llm_timeout_s),
            llm_max_rounds=_as_int(e.get("LLM_MAX_ROUNDS"), cls.llm_max_rounds),
            silence_timeout_s=_as_float(e.get("SILENCE_TIMEOUT_S"), cls.silence_timeout_s),
            silence_max_prompts=_as_int(e.get("SILENCE_MAX_PROMPTS"), cls.silence_max_prompts),
            store_path=Path(e.get("STORE_PATH", str(cls.store_path))),
            data_dir=Path(e.get("DATA_DIR", str(cls.data_dir))),
        )
