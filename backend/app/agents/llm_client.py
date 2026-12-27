from __future__ import annotations

import json
import logging
import time
from typing import Any, Optional

from app.config import settings


logger = logging.getLogger(__name__)


class LLMClient:
    """Provider-agnostic LLM adapter (OpenAI, Gemini, or explicit deterministic local mode)."""

    def active_provider(self) -> str:
        pref = settings.LLM_PROVIDER.lower().strip()
        if pref == "local":
            return "deterministic_local"
        if pref == "openai" and settings.OPENAI_API_KEY:
            return "openai"
        if pref == "gemini" and settings.GEMINI_API_KEY:
            return "gemini"
        if settings.OPENAI_API_KEY:
            return "openai"
        if settings.GEMINI_API_KEY:
            return "gemini"
        return "deterministic_local"

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
        max_retries: int = 1,
        timeout_seconds: float = 8.0,
    ) -> dict[str, Any]:
        provider = self.active_provider()
        if provider == "deterministic_local":
            return {
                "text": fallback_text,
                "provider": "deterministic_local",
                "tokens_in": len(user_prompt.split()),
                "tokens_out": len(fallback_text.split()),
                "estimated_cost_usd": 0.0,
                "used_fallback": False,
            }

        for attempt in range(max_retries + 1):
            start = time.perf_counter()
            try:
                if provider == "openai":
                    from openai import OpenAI

                    client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=timeout_seconds)
                    resp = client.chat.completions.create(
                        model=settings.OPENAI_MODEL,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        temperature=0.2,
                        max_tokens=350,
                    )
                    text = resp.choices[0].message.content or fallback_text
                    usage = getattr(resp, "usage", None)
                    t_in = getattr(usage, "prompt_tokens", 0) or 0
                    t_out = getattr(usage, "completion_tokens", 0) or 0
                    cost = round((t_in * 0.15 + t_out * 0.60) / 1_000_000, 6)
                    return {
                        "text": text,
                        "provider": "openai",
                        "tokens_in": t_in,
                        "tokens_out": t_out,
                        "estimated_cost_usd": cost,
                        "used_fallback": False,
                    }

                if provider == "gemini":
                    from google import genai
                    from google.genai import types

                    client = genai.Client(
                        api_key=settings.GEMINI_API_KEY,
                        http_options=types.HttpOptions(api_version="v1beta"),
                    )
                    resp = client.models.generate_content(
                        model=settings.GEMINI_MODEL,
                        contents=f"{system_prompt}\n\n{user_prompt}",
                    )
                    text = (resp.text or "").strip() or fallback_text
                    t_in = len(user_prompt.split())
                    t_out = len(text.split())
                    cost = round((t_in * 0.10 + t_out * 0.40) / 1_000_000, 6)
                    return {
                        "text": text,
                        "provider": "gemini",
                        "tokens_in": t_in,
                        "tokens_out": t_out,
                        "estimated_cost_usd": cost,
                        "used_fallback": False,
                    }
            except Exception as exc:
                logger.warning("LLM call failed (attempt %d, provider=%s): %s", attempt + 1, provider, exc)
                if attempt >= max_retries:
                    break

        return {
            "text": fallback_text,
            "provider": f"{provider}_fallback_local",
            "tokens_in": len(user_prompt.split()),
            "tokens_out": len(fallback_text.split()),
            "estimated_cost_usd": 0.0,
            "used_fallback": True,
        }


llm_client = LLMClient()
