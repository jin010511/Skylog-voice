"""Backend selection from settings."""

from __future__ import annotations

import logging

from ..config import Settings
from .anthropic_backend import AnthropicBackend
from .openai_compat import OpenAICompatibleBackend
from .policy import PolicyBackend

log = logging.getLogger(__name__)

GEMINI_OPENAI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"


def build_backend(settings: Settings):
    mode = (settings.llm_mode or "offline").lower()
    if mode == "anthropic":
        if not settings.llm_api_key:
            log.warning("LLM_MODE=anthropic without LLM_API_KEY; using offline policy")
            return PolicyBackend()
        return AnthropicBackend(
            model=settings.llm_model or "claude-3-5-haiku-latest",
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url or "https://api.anthropic.com/v1",
            timeout_s=settings.llm_timeout_s,
        )
    if mode in {"openai", "gemini"}:
        if not settings.llm_api_key:
            log.warning("LLM_MODE=%s without LLM_API_KEY; using offline policy", mode)
            return PolicyBackend()
        base = settings.llm_base_url or (
            GEMINI_OPENAI_BASE if mode == "gemini" else "https://api.openai.com/v1"
        )
        return OpenAICompatibleBackend(
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=base,
            timeout_s=settings.llm_timeout_s,
            provider_name=mode,
        )
    return PolicyBackend()
