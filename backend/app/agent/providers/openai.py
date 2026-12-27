from __future__ import annotations

import json
import time
import uuid
from typing import Any, Dict, List

from app.agent.config import agent_settings
from app.agent.providers.base import ProviderUnavailableError


class OpenAIResponsesProvider:
    """Optional cloud adapter using the OpenAI Responses API with strict cost limits."""

    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float | None = None) -> None:
        self.model = model or agent_settings.TWIGGY_OPENAI_MODEL or "gpt-4o-mini"
        self.api_key = api_key if api_key is not None else agent_settings.OPENAI_API_KEY
        self.timeout = timeout if timeout is not None else min(agent_settings.AI_REQUEST_TIMEOUT, 30.0)
        self.provider_name = f"openai:{self.model}"

    async def check_health(self) -> Dict[str, Any]:
        t0 = time.perf_counter()
        if not (self.api_key or "").strip():
            return {"openai_available": False, "model_available": False, "configured": False, "latency_ms": 0.0}
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=self.api_key, timeout=3.5)
            await client.models.retrieve(self.model)
            return {
                "openai_available": True,
                "model_available": True,
                "configured": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except Exception as exc:
            return {
                "openai_available": False,
                "model_available": False,
                "configured": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error_type": type(exc).__name__,
            }

    @staticmethod
    def _to_responses_tools(tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        converted: List[Dict[str, Any]] = []
        for t in tools:
            fn = t.get("function") or {}
            if not fn.get("name"):
                continue
            converted.append(
                {
                    "type": "function",
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "parameters": fn.get("parameters", {"type": "object", "properties": {}}),
                }
            )
        return converted

    @staticmethod
    def _to_responses_input(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "tool":
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": msg.get("call_id") or f"call_{msg.get('tool_name', 'tool')}",
                        "output": str(msg.get("content", "")),
                    }
                )
            elif role in {"system", "developer", "user", "assistant"}:
                content = str(msg.get("content") or "")
                if content:
                    items.append({"role": role if role != "system" else "developer", "content": content})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    cid = tc.get("id") or f"call_{uuid.uuid4().hex[:8]}"
                    args = fn.get("arguments", {})
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": cid,
                            "name": fn.get("name", ""),
                            "arguments": args if isinstance(args, str) else json.dumps(args),
                        }
                    )
        return items

    async def generate(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not self.api_key:
            raise ProviderUnavailableError("OPENAI_API_KEY is not configured for OpenAI fallback.")
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=self.api_key, timeout=self.timeout)
            resp = await client.responses.create(
                model=self.model,
                input=self._to_responses_input(messages),
                tools=self._to_responses_tools(tools) if tools else None,
            )
            tool_calls: List[Dict[str, Any]] = []
            text_chunks: List[str] = []
            for item in getattr(resp, "output", []) or []:
                itype = getattr(item, "type", "")
                if itype == "function_call":
                    tool_calls.append(
                        {
                            "id": getattr(item, "call_id", f"call_{uuid.uuid4().hex[:8]}"),
                            "type": "function",
                            "function": {
                                "name": getattr(item, "name", ""),
                                "arguments": getattr(item, "arguments", "{}"),
                            },
                        }
                    )
                elif itype == "message":
                    for part in getattr(item, "content", []) or []:
                        if getattr(part, "text", None):
                            text_chunks.append(part.text)
            text = (getattr(resp, "output_text", None) or "\n".join(text_chunks)).strip()
            usage = getattr(resp, "usage", None)
            in_toks = getattr(usage, "input_tokens", 0) or 0
            out_toks = getattr(usage, "output_tokens", 0) or 0
            est_cost = round((in_toks * 0.15 + out_toks * 0.60) / 1_000_000, 6)
            if est_cost > agent_settings.TWIGGY_OPENAI_MAX_COST_USD:
                raise ProviderUnavailableError("OpenAI fallback single-turn cost cap exceeded.")
            return {
                "role": "assistant",
                "content": text,
                "tool_calls": tool_calls,
                "usage": {"prompt_eval_count": in_toks, "eval_count": out_toks, "estimated_cost_usd": est_cost},
            }
        except ProviderUnavailableError:
            raise
        except Exception as exc:
            raise ProviderUnavailableError(f"OpenAI Responses API error: {exc}") from exc
