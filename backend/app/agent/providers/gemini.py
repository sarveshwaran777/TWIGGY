from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

from app.agent.config import agent_settings
from app.agent.providers.base import (
    ModelNotFoundError,
    ProviderBusyError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.agent.providers.response_filter import (
    SAFE_FILTER_FALLBACK,
    SafeBufferedStreamFilter,
    StreamingThinkFilter,
    sanitize_customer_response,
)


logger = logging.getLogger(__name__)
_SECRET_PATTERN = re.compile(r"(?:AQ\.[A-Za-z0-9._-]{8,}|AIza[A-Za-z0-9_-]{8,})")


class GeminiProvider:
    """Async Google Gemini provider adapter using google-genai with function calling & streaming safety."""

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.model = (model or agent_settings.GEMINI_MODEL or "gemini-3.1-flash-lite-preview").strip()
        self.api_key = (api_key if api_key is not None else agent_settings.GEMINI_API_KEY).strip()
        self.timeout = float(timeout if timeout is not None else min(float(agent_settings.AI_REQUEST_TIMEOUT or 180.0), 45.0))
        self.provider_name = f"gemini:{self.model}"
        self._client_cache: Dict[int, Any] = {}

    def _redact(self, message: str) -> str:
        out = _SECRET_PATTERN.sub("[REDACTED]", message)
        if self.api_key:
            out = out.replace(self.api_key, "[REDACTED]")
        return out

    def _get_client(self, timeout_ms: int):
        from google import genai
        from google.genai import types

        if not self.api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured.")
        cached = self._client_cache.get(timeout_ms)
        if cached is not None:
            return cached
        client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(timeout=max(1000, int(timeout_ms)), api_version="v1beta"),
        )
        self._client_cache[timeout_ms] = client
        return client

    @staticmethod
    def _parse_json_object(raw: Any) -> Dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                return {}
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
                return {"value": parsed}
            except ValueError:
                return {"raw": text}
        return {"value": raw}

    def _to_gemini_inputs(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]
    ) -> tuple[Optional[str], List[Any], Optional[List[Any]]]:
        from google.genai import types

        system_parts: List[str] = []
        contents: List[types.Content] = []
        pending_tool_parts: List[types.Part] = []

        def _flush_tool_parts() -> None:
            if pending_tool_parts:
                contents.append(types.Content(role="user", parts=list(pending_tool_parts)))
                pending_tool_parts.clear()

        for msg in messages:
            role = str(msg.get("role") or "user").lower().strip()
            if role in {"system", "developer"}:
                txt = str(msg.get("content") or "").strip()
                if txt:
                    system_parts.append(txt)
                continue

            if role == "tool":
                tool_name = str(msg.get("tool_name") or "tool").strip() or "tool"
                resp_obj = self._parse_json_object(msg.get("content"))
                pending_tool_parts.append(
                    types.Part.from_function_response(name=tool_name, response=resp_obj)
                )
                continue

            _flush_tool_parts()

            if role == "user":
                txt = str(msg.get("content") or "")
                contents.append(types.Content(role="user", parts=[types.Part.from_text(text=txt)]))
            elif role == "assistant":
                parts: List[types.Part] = []
                txt = str(msg.get("content") or "")
                if txt:
                    parts.append(types.Part.from_text(text=txt))
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    fname = str(fn.get("name") or "").strip()
                    if not fname:
                        continue
                    fargs = self._parse_json_object(fn.get("arguments"))
                    raw_ts = tc.get("thought_signature")
                    ts_bytes: Optional[bytes] = None
                    if isinstance(raw_ts, (bytes, bytearray)):
                        ts_bytes = bytes(raw_ts)
                    elif isinstance(raw_ts, str) and raw_ts:
                        try:
                            ts_bytes = base64.b64decode(raw_ts)
                        except Exception:
                            ts_bytes = None
                    if ts_bytes is not None:
                        parts.append(
                            types.Part(
                                function_call=types.FunctionCall(name=fname, args=fargs),
                                thought_signature=ts_bytes,
                            )
                        )
                    else:
                        parts.append(types.Part.from_function_call(name=fname, args=fargs))
                if parts:
                    contents.append(types.Content(role="model", parts=parts))

        _flush_tool_parts()
        if not contents:
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text="Hello")]))

        gemini_tools: Optional[List[types.Tool]] = None
        if tools:
            decls: List[types.FunctionDeclaration] = []
            for t in tools:
                fn = t.get("function") or {}
                name = str(fn.get("name") or "").strip()
                if not name:
                    continue
                params = fn.get("parameters") or {"type": "object", "properties": {}}
                decls.append(
                    types.FunctionDeclaration(
                        name=name,
                        description=str(fn.get("description") or ""),
                        parameters_json_schema=params,
                    )
                )
            if decls:
                gemini_tools = [types.Tool(function_declarations=decls)]

        sys_instr = "\n\n".join(system_parts) if system_parts else None
        return sys_instr, contents, gemini_tools

    def _build_config(
        self,
        sys_instr: Optional[str],
        gemini_tools: Optional[List[Any]],
        num_predict: int | None = None,
    ) -> Any:
        from google.genai import types

        cfg_kwargs: Dict[str, Any] = {
            "temperature": 0.2,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if sys_instr:
            cfg_kwargs["system_instruction"] = sys_instr
        if gemini_tools:
            cfg_kwargs["tools"] = gemini_tools
        if num_predict is not None and int(num_predict) > 0:
            cfg_kwargs["max_output_tokens"] = int(num_predict)
        return types.GenerateContentConfig(**cfg_kwargs)

    @staticmethod
    def _extract_parts(response: Any) -> tuple[str, List[Dict[str, Any]], bool]:
        text_chunks: List[str] = []
        tool_calls: List[Dict[str, Any]] = []
        saw_thought = False
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                if getattr(part, "thought", False):
                    saw_thought = True
                    continue
                fc = getattr(part, "function_call", None)
                if fc is not None and getattr(fc, "name", None):
                    raw_ts = getattr(part, "thought_signature", None)
                    ts_b64 = (
                        base64.b64encode(raw_ts).decode("ascii")
                        if isinstance(raw_ts, (bytes, bytearray))
                        else raw_ts
                    )
                    entry: Dict[str, Any] = {
                        "id": f"call_{uuid.uuid4().hex[:10]}",
                        "type": "function",
                        "function": {
                            "name": str(fc.name),
                            "arguments": dict(getattr(fc, "args", None) or {}),
                        },
                    }
                    if ts_b64:
                        entry["thought_signature"] = ts_b64
                    tool_calls.append(entry)
                elif getattr(part, "text", None):
                    text_chunks.append(str(part.text))
        elif getattr(response, "text", None):
            text_chunks.append(str(response.text))
        return "".join(text_chunks), tool_calls, saw_thought

    def _map_exception(self, exc: Exception, eff_timeout: float) -> ProviderUnavailableError:
        if isinstance(exc, (ModelNotFoundError, ProviderTimeoutError, ProviderBusyError, ProviderResponseError, ProviderUnavailableError)):
            return exc
        msg = self._redact(str(exc))
        low = msg.lower()
        code = getattr(exc, "code", None)
        if isinstance(exc, asyncio.TimeoutError) or code in {504, 408} or "deadline_exceeded" in low or "timed out" in low:
            return ProviderTimeoutError(f"Gemini timed out after {eff_timeout:.1f}s")
        if code == 404 or "not_found" in low or "no longer available" in low:
            return ModelNotFoundError(f"Gemini model '{self.model}' unavailable: {msg[:180]}")
        if code == 429 or "resource_exhausted" in low or "quota" in low:
            return ProviderBusyError(f"Gemini rate/quota limit reached: {msg[:180]}")
        return ProviderUnavailableError(f"Gemini API unavailable: {type(exc).__name__}: {msg[:180]}")

    async def check_health(self) -> Dict[str, Any]:
        t0 = time.perf_counter()
        if not self.api_key:
            return {
                "gemini_available": False,
                "model_available": False,
                "configured": False,
                "latency_ms": 0.0,
            }
        try:
            client = self._get_client(timeout_ms=3000)
            await asyncio.wait_for(client.aio.models.get(model=self.model), timeout=3.5)
            return {
                "gemini_available": True,
                "model_available": True,
                "configured": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except Exception as exc:
            return {
                "gemini_available": False,
                "model_available": False,
                "configured": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error_type": type(exc).__name__,
            }

    async def health_check(self) -> Dict[str, Any]:
        info = await self.check_health()
        return {
            "available": info["gemini_available"],
            "model_available": info["model_available"],
            "latency_ms": info["latency_ms"],
        }

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: int | None = None,
        timeout_override: float | None = None,
    ) -> Dict[str, Any]:
        if not self.api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured.")
        eff_timeout = max(0.5, float(timeout_override if timeout_override is not None else self.timeout))
        t0 = time.perf_counter()
        sys_instr, contents, gemini_tools = self._to_gemini_inputs(messages, tools)
        config = self._build_config(sys_instr, gemini_tools, num_predict=num_predict)
        client = self._get_client(timeout_ms=int(eff_timeout * 1000))

        try:
            resp = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                ),
                timeout=eff_timeout,
            )
        except Exception as exc:
            raise self._map_exception(exc, eff_timeout) from exc

        raw_text, tool_calls, saw_thought = self._extract_parts(resp)
        clean_text, filter_flags = sanitize_customer_response(
            raw_text, thinking_field="[thought_part]" if saw_thought else None
        )
        um = getattr(resp, "usage_metadata", None)
        prompt_toks = int(getattr(um, "prompt_token_count", 0) or 0)
        cand_toks = int(getattr(um, "candidates_token_count", 0) or 0)
        est_cost = round((prompt_toks * 0.075 + cand_toks * 0.30) / 1_000_000, 6)

        return {
            "role": "assistant",
            "content": clean_text,
            "tool_calls": tool_calls,
            "filter_flags": filter_flags,
            "usage": {
                "prompt_eval_count": prompt_toks,
                "eval_count": cand_toks,
                "total_duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                "estimated_cost_usd": est_cost,
            },
        }

    async def stream_generate(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: int | None = None,
        safe_buffer: bool = True,
        hold_chars: int = 128,
        timeout_override: float | None = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        if not self.api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured.")
        eff_timeout = max(0.5, float(timeout_override if timeout_override is not None else self.timeout))
        t0 = time.perf_counter()
        sys_instr, contents, gemini_tools = self._to_gemini_inputs(messages, tools)
        config = self._build_config(sys_instr, gemini_tools, num_predict=num_predict)
        client = self._get_client(timeout_ms=int(eff_timeout * 1000))

        think_filter = SafeBufferedStreamFilter(hold_chars=hold_chars) if safe_buffer else StreamingThinkFilter()
        collected_calls: List[Dict[str, Any]] = []
        emitted_parts: List[str] = []
        usage_stats: Dict[str, Any] = {}
        saw_thinking_field = False

        try:
            stream_iter = await asyncio.wait_for(
                client.aio.models.generate_content_stream(
                    model=self.model,
                    contents=contents,
                    config=config,
                ),
                timeout=eff_timeout,
            )
            async for chunk in stream_iter:
                if (time.perf_counter() - t0) > eff_timeout:
                    raise asyncio.TimeoutError("Gemini stream exceeded timeout")
                delta_raw, chunk_calls, chunk_thought = self._extract_parts(chunk)
                if chunk_thought:
                    saw_thinking_field = True
                if delta_raw:
                    safe_delta = think_filter.feed(delta_raw)
                    if safe_delta:
                        emitted_parts.append(safe_delta)
                        yield {"type": "token", "delta": safe_delta}
                if chunk_calls:
                    collected_calls.extend(chunk_calls)
                um = getattr(chunk, "usage_metadata", None)
                if um is not None:
                    prompt_toks = int(getattr(um, "prompt_token_count", 0) or 0)
                    cand_toks = int(getattr(um, "candidates_token_count", 0) or 0)
                    usage_stats = {
                        "prompt_eval_count": prompt_toks,
                        "eval_count": cand_toks,
                        "estimated_cost_usd": round((prompt_toks * 0.075 + cand_toks * 0.30) / 1_000_000, 6),
                    }
        except Exception as exc:
            raise self._map_exception(exc, eff_timeout) from exc

        tail = think_filter.flush()
        if tail:
            emitted_parts.append(tail)
            yield {"type": "token", "delta": tail}

        if collected_calls:
            yield {"type": "tool_calls", "tool_calls": collected_calls}

        clean_text = "".join(emitted_parts).strip()
        filtered_reasoning = (
            bool(saw_thinking_field)
            or (think_filter.had_filtered_reasoning if safe_buffer else think_filter.saw_think)
        )
        failed_closed = bool(getattr(think_filter, "failed_closed", False))
        if not clean_text and filtered_reasoning and not collected_calls:
            clean_text = SAFE_FILTER_FALLBACK
            failed_closed = True
            yield {"type": "token", "delta": clean_text}

        usage_stats["total_duration_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        yield {
            "type": "done",
            "usage": usage_stats,
            "saw_think": bool(think_filter.saw_think or saw_thinking_field),
            "filtered_reasoning": filtered_reasoning,
            "failed_closed": failed_closed,
            "clean_text": clean_text,
        }
