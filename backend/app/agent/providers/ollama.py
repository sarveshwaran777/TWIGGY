from __future__ import annotations

import asyncio
import ctypes
import gc
import json
import logging
import sys
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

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
_INFERENCE_SEMAPHORES: Dict[int, tuple[int, asyncio.Semaphore]] = {}
_IN_OLLAMA_TURN_SLOT: ContextVar[bool] = ContextVar("_in_ollama_turn_slot", default=False)


def _read_host_avail_mb() -> Optional[float]:
    if sys.platform != "win32":
        return None
    try:
        class _MEMSTAT(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_uint32),
                ("dwMemoryLoad", ctypes.c_uint32),
                ("ullTotalPhys", ctypes.c_uint64),
                ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64),
                ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64),
                ("ullAvailVirtual", ctypes.c_uint64),
                ("sullAvailExtendedVirtual", ctypes.c_uint64),
            ]
        mem = _MEMSTAT(dwLength=ctypes.sizeof(_MEMSTAT))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return round(mem.ullAvailPhys / (1024 * 1024), 1)
    except Exception:
        pass
    return None


@asynccontextmanager
async def ollama_inference_slot(timeout: Optional[float] = None):
    """Serialize concurrent Ollama inference calls on single-GPU/RAM-constrained hosts."""
    if _IN_OLLAMA_TURN_SLOT.get() or not agent_settings.PHASE_D2_HARDENING_ENABLED:
        yield {"queued_ms": 0.0}
        return

    loop = asyncio.get_running_loop()
    limit = max(1, int(agent_settings.OLLAMA_MAX_CONCURRENT_REQUESTS))
    key = id(loop)
    cached = _INFERENCE_SEMAPHORES.get(key)
    if cached is None or cached[0] != limit:
        sem = asyncio.Semaphore(limit)
        _INFERENCE_SEMAPHORES[key] = (limit, sem)
    else:
        sem = cached[1]

    t_q0 = time.perf_counter()
    q_timeout = max(0.01, float(agent_settings.OLLAMA_QUEUE_TIMEOUT_SECONDS if timeout is None else timeout))
    try:
        await asyncio.wait_for(sem.acquire(), timeout=q_timeout)
    except asyncio.TimeoutError as exc:
        raise ProviderBusyError(
            f"AI assistant is currently busy; queued request timed out after {q_timeout:.1f}s"
        ) from exc

    tok = _IN_OLLAMA_TURN_SLOT.set(True)
    try:
        yield {"queued_ms": round((time.perf_counter() - t_q0) * 1000, 1)}
    finally:
        _IN_OLLAMA_TURN_SLOT.reset(tok)
        sem.release()


class OllamaProvider:
    """Async Ollama native /api/chat adapter for Qwen3 4B with streaming, think=false, connection reuse, and reasoning filtering."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        think: bool | None = None,
        keep_alive: str | None = None,
        num_ctx: int | None = None,
        num_predict: int | None = None,
        api_key: str | None = None,
    ) -> None:
        self.model = model or agent_settings.OLLAMA_MODEL or agent_settings.TWIGGY_MODEL
        self.base_url = (base_url or agent_settings.OLLAMA_BASE_URL or agent_settings.TWIGGY_OLLAMA_URL).rstrip("/")
        self.api_key = (api_key if api_key is not None else agent_settings.OLLAMA_API_KEY).strip()
        self.timeout = float(timeout if timeout is not None else agent_settings.AI_REQUEST_TIMEOUT)
        self.think = agent_settings.OLLAMA_THINK if think is None else think
        self.keep_alive = keep_alive or agent_settings.OLLAMA_KEEP_ALIVE
        self.num_ctx = num_ctx if num_ctx is not None else agent_settings.OLLAMA_NUM_CTX
        self.num_predict = num_predict if num_predict is not None else agent_settings.OLLAMA_NUM_PREDICT
        self.provider_name = f"ollama:{self.model}"
        self._clients_by_loop: Dict[int, httpx.AsyncClient] = {}
        self._locks_by_loop: Dict[int, asyncio.Lock] = {}
        self._supports_think: bool | None = None

    def _auth_headers(self) -> Dict[str, str]:
        if not self.api_key:
            return {}
        return {"Authorization": f"Bearer {self.api_key}"}

    def _get_switch_lock(self) -> asyncio.Lock:
        loop_id = id(asyncio.get_running_loop())
        lock = self._locks_by_loop.get(loop_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks_by_loop[loop_id] = lock
        return lock

    async def list_running_models(self) -> List[Dict[str, Any]]:
        client = self._get_client()
        try:
            resp = await client.get(f"{self.base_url}/api/ps", timeout=3.0)
            if resp.status_code != 200:
                return []
            data = resp.json()
            models = data.get("models") if isinstance(data, dict) else []
            return [m for m in (models or []) if isinstance(m, dict)]
        except Exception:
            return []

    async def unload_model(self, model_name: Optional[str] = None) -> bool:
        target = model_name or self.model
        client = self._get_client()
        try:
            resp = await client.post(
                f"{self.base_url}/api/chat",
                json={"model": target, "messages": [], "keep_alive": 0},
                timeout=15.0,
            )
            return resp.status_code == 200
        except Exception:
            return False

    async def ensure_exclusive_residency(self) -> Dict[str, Any]:
        """Evict other loaded Ollama models and confirm eviction before loading the next model (7.7 GB RAM safety)."""
        t0 = time.perf_counter()
        avail_before = _read_host_avail_mb()
        if not agent_settings.OLLAMA_SEQUENTIAL_RESIDENCY:
            return {
                "unloaded": [],
                "eviction_verified": True,
                "avail_mb_before": avail_before,
                "avail_mb_after": avail_before,
                "switch_latency_ms": 0.0,
            }
        async with self._get_switch_lock():
            running = await self.list_running_models()
            unloaded: List[str] = []
            for entry in running:
                rname = str(entry.get("name") or entry.get("model") or "").strip()
                if rname and rname != self.model:
                    if await self.unload_model(rname):
                        unloaded.append(rname)

            verified = True
            if unloaded and agent_settings.PHASE_D2_HARDENING_ENABLED:
                unloaded_set = set(unloaded)
                verified = False
                for _poll in range(6):
                    still = await self.list_running_models()
                    still_names = {
                        str(e.get("name") or e.get("model") or "").strip()
                        for e in still
                        if isinstance(e, dict)
                    }
                    if not (still_names & unloaded_set):
                        verified = True
                        break
                    await asyncio.sleep(0.1)
                gc.collect()

            return {
                "unloaded": unloaded,
                "eviction_verified": verified,
                "avail_mb_before": avail_before,
                "avail_mb_after": _read_host_avail_mb(),
                "switch_latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            }

    def _get_client(self) -> httpx.AsyncClient:
        loop_id = id(asyncio.get_running_loop())
        client = self._clients_by_loop.get(loop_id)
        if client is None or client.is_closed:
            kwargs: Dict[str, Any] = {
                "timeout": httpx.Timeout(timeout=self.timeout, connect=5.0, read=self.timeout, write=15.0, pool=10.0),
                "limits": httpx.Limits(max_connections=20, max_keepalive_connections=10),
            }
            if self.api_key:
                kwargs["headers"] = self._auth_headers()
            client = httpx.AsyncClient(**kwargs)
            self._clients_by_loop[loop_id] = client
        return client

    async def aclose(self) -> None:
        for client in list(self._clients_by_loop.values()):
            if not client.is_closed:
                await client.aclose()
        self._clients_by_loop.clear()

    def _build_payload(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        stream: bool,
        num_predict_override: int | None = None,
        include_think: bool | None = None,
        num_ctx_override: int | None = None,
    ) -> Dict[str, Any]:
        use_think_flag = (self._supports_think is not False) if include_think is None else include_think
        prepared_msgs: List[Dict[str, Any]] = []
        for idx, msg in enumerate(messages):
            copied = dict(msg)
            content = str(copied.get("content") or "")
            if use_think_flag and not self.think and idx == 0 and copied.get("role") == "system":
                if "/no_think" not in content:
                    copied["content"] = f"{content}\n/no_think".strip()
            elif not use_think_flag and idx == 0 and copied.get("role") == "system":
                copied["content"] = content.replace(" /no_think", "").replace("\n/no_think", "").replace("/no_think", "").strip()
            prepared_msgs.append(copied)

        effective_num_predict = int(num_predict_override) if num_predict_override is not None else int(self.num_predict)
        effective_num_ctx = int(num_ctx_override) if num_ctx_override is not None else int(self.num_ctx)
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": prepared_msgs,
            "stream": stream,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": 0.2,
                "num_ctx": effective_num_ctx,
                "num_predict": effective_num_predict,
            },
        }
        if use_think_flag:
            payload["think"] = self.think
        if tools:
            payload["tools"] = tools
        return payload

    def _model_matches(self, installed_models: List[str]) -> bool:
        target = self.model.lower().strip()
        target_base = target.split(":", 1)[0]
        for m in installed_models:
            low = m.lower().strip()
            if low == target or (":" not in target and low.startswith(f"{target_base}:")):
                return True
        return False

    async def check_health(self) -> Dict[str, Any]:
        t0 = time.perf_counter()
        try:
            hc_kwargs: Dict[str, Any] = {"timeout": httpx.Timeout(timeout=3.0, connect=2.0)}
            if self.api_key:
                hc_kwargs["headers"] = self._auth_headers()
            async with httpx.AsyncClient(**hc_kwargs) as hc:
                res = await hc.get(f"{self.base_url}/api/tags")
                res.raise_for_status()
                body = res.json()
                models = [str(m.get("name") or "") for m in body.get("models", []) if isinstance(m, dict)]
                return {
                    "ollama_available": True,
                    "model_available": self._model_matches(models),
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
        except Exception as exc:
            return {
                "ollama_available": False,
                "model_available": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error_type": type(exc).__name__,
            }

    async def health_check(self) -> Dict[str, Any]:
        """Backward-compatible wrapper returning sanitized health flags."""
        info = await self.check_health()
        return {
            "available": info["ollama_available"],
            "model_available": info["model_available"],
            "latency_ms": info["latency_ms"],
        }

    def _raise_for_http_error(self, response: httpx.Response) -> None:
        if response.status_code == 404:
            raise ModelNotFoundError(f"Ollama model '{self.model}' not found or /api/chat missing (HTTP 404)")
        if response.status_code >= 500:
            raise ProviderUnavailableError(f"Ollama server error (HTTP {response.status_code})")
        if response.status_code >= 400:
            text_low = response.text.lower()
            if "not found" in text_low or "model" in text_low:
                raise ModelNotFoundError(f"Ollama rejected model '{self.model}': HTTP {response.status_code}")
            raise ProviderUnavailableError(f"Ollama request rejected (HTTP {response.status_code})")

    def _request_timeout(self, timeout_override: float | None = None) -> tuple[float, httpx.Timeout]:
        eff = max(0.05, float(timeout_override if timeout_override is not None else self.timeout))
        return eff, httpx.Timeout(timeout=eff, connect=5.0, read=eff, write=15.0, pool=10.0)

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: int | None = None,
        num_ctx: int | None = None,
        timeout_override: float | None = None,
    ) -> Dict[str, Any]:
        payload = self._build_payload(
            messages,
            tools,
            stream=False,
            num_predict_override=num_predict,
            num_ctx_override=num_ctx,
        )
        eff_timeout, req_timeout = self._request_timeout(timeout_override)
        client = self._get_client()
        async with ollama_inference_slot():
            try:
                response = await client.post(f"{self.base_url}/api/chat", json=payload, timeout=req_timeout)
                if (
                    response.status_code == 400
                    and "does not support thinking" in response.text.lower()
                    and self._supports_think is not False
                ):
                    self._supports_think = False
                    payload = self._build_payload(
                        messages,
                        tools,
                        stream=False,
                        num_predict_override=num_predict,
                        include_think=False,
                        num_ctx_override=num_ctx,
                    )
                    response = await client.post(f"{self.base_url}/api/chat", json=payload, timeout=req_timeout)
                if response.status_code >= 400:
                    self._raise_for_http_error(response)
                try:
                    data = response.json()
                except ValueError as exc:
                    raise ProviderResponseError("Malformed non-JSON response from Ollama /api/chat") from exc

                if not isinstance(data, dict):
                    raise ProviderResponseError("Ollama response root must be a JSON object")
                if data.get("error"):
                    err_txt = str(data["error"])
                    if "not found" in err_txt.lower():
                        raise ModelNotFoundError(f"Ollama model error: {err_txt}")
                    raise ProviderResponseError(f"Ollama returned error: {err_txt}")

                message = data.get("message")
                if not isinstance(message, dict):
                    raise ProviderResponseError("Malformed response from Ollama /api/chat: missing 'message' object")

                clean_text, filter_flags = sanitize_customer_response(
                    message.get("content"), thinking_field=message.get("thinking")
                )
                tool_calls = message.get("tool_calls") or []
                if not isinstance(tool_calls, list):
                    raise ProviderResponseError("Malformed tool_calls list in Ollama response")

                return {
                    "role": message.get("role", "assistant"),
                    "content": clean_text,
                    "tool_calls": tool_calls,
                    "filter_flags": filter_flags,
                    "usage": {
                        "prompt_eval_count": int(data.get("prompt_eval_count") or 0),
                        "eval_count": int(data.get("eval_count") or 0),
                        "total_duration_ms": round(int(data.get("total_duration") or 0) / 1_000_000, 1),
                        "load_duration_ms": round(int(data.get("load_duration") or 0) / 1_000_000, 1),
                    },
                }
            except (ModelNotFoundError, ProviderResponseError, ProviderUnavailableError):
                raise
            except (httpx.ConnectError, httpx.NetworkError) as exc:
                raise ProviderUnavailableError(f"Ollama service unavailable: {type(exc).__name__}") from exc
            except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
                raise ProviderTimeoutError(f"Ollama timed out after {eff_timeout}s: {type(exc).__name__}") from exc
            except httpx.HTTPError as exc:
                raise ProviderUnavailableError(f"Ollama HTTP client error: {type(exc).__name__}") from exc

    async def stream_generate(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        num_predict: int | None = None,
        safe_buffer: bool = True,
        hold_chars: int = 128,
        num_ctx: int | None = None,
        timeout_override: float | None = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Stream normalized content tokens and tool_calls from Ollama /api/chat with buffered reasoning safety."""
        client = self._get_client()
        think_filter = SafeBufferedStreamFilter(hold_chars=hold_chars) if safe_buffer else StreamingThinkFilter()
        collected_calls: List[Dict[str, Any]] = []
        emitted_parts: List[str] = []
        usage_stats: Dict[str, Any] = {}
        saw_thinking_field = False
        eff_timeout, req_timeout = self._request_timeout(timeout_override)

        async with ollama_inference_slot():
            for attempt in range(2):
                payload = self._build_payload(
                    messages,
                    tools,
                    stream=True,
                    num_predict_override=num_predict,
                    num_ctx_override=num_ctx,
                )
                retry_without_think = False
                try:
                    async with client.stream(
                        "POST", f"{self.base_url}/api/chat", json=payload, timeout=req_timeout
                    ) as response:
                        if response.status_code >= 400:
                            await response.aread()
                            if (
                                attempt == 0
                                and response.status_code == 400
                                and "does not support thinking" in response.text.lower()
                                and self._supports_think is not False
                            ):
                                self._supports_think = False
                                retry_without_think = True
                            else:
                                self._raise_for_http_error(response)

                        if not retry_without_think:
                            async for line in response.aiter_lines():
                                raw_line = line.strip()
                                if not raw_line:
                                    continue
                                try:
                                    chunk = json.loads(raw_line)
                                except ValueError as exc:
                                    raise ProviderResponseError("Malformed NDJSON chunk from Ollama stream") from exc

                                if not isinstance(chunk, dict):
                                    raise ProviderResponseError("Ollama stream chunk must be a JSON object")
                                if chunk.get("error"):
                                    err_txt = str(chunk["error"])
                                    if "not found" in err_txt.lower():
                                        raise ModelNotFoundError(f"Ollama model error: {err_txt}")
                                    raise ProviderResponseError(f"Ollama stream error: {err_txt}")

                                msg = chunk.get("message") or {}
                                if isinstance(msg, dict):
                                    if msg.get("thinking"):
                                        saw_thinking_field = True
                                    # Explicitly discard msg.get("thinking") so thinking never reaches customer output
                                    delta = msg.get("content") or ""
                                    if delta:
                                        safe_delta = think_filter.feed(str(delta))
                                        if safe_delta:
                                            emitted_parts.append(safe_delta)
                                            yield {"type": "token", "delta": safe_delta}
                                    if isinstance(msg.get("tool_calls"), list) and msg["tool_calls"]:
                                        collected_calls.extend(msg["tool_calls"])

                                if chunk.get("done"):
                                    usage_stats = {
                                        "prompt_eval_count": int(chunk.get("prompt_eval_count") or 0),
                                        "eval_count": int(chunk.get("eval_count") or 0),
                                        "total_duration_ms": round(int(chunk.get("total_duration") or 0) / 1_000_000, 1),
                                        "load_duration_ms": round(int(chunk.get("load_duration") or 0) / 1_000_000, 1),
                                    }

                    if retry_without_think:
                        continue
                    break
                except (ModelNotFoundError, ProviderResponseError, ProviderUnavailableError):
                    raise
                except (httpx.ConnectError, httpx.NetworkError) as exc:
                    raise ProviderUnavailableError(f"Ollama stream unavailable: {type(exc).__name__}") from exc
                except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
                    raise ProviderTimeoutError(f"Ollama stream timed out after {eff_timeout}s") from exc
                except httpx.HTTPError as exc:
                    raise ProviderUnavailableError(f"Ollama stream HTTP error: {type(exc).__name__}") from exc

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

        yield {
            "type": "done",
            "usage": usage_stats,
            "saw_think": bool(think_filter.saw_think or saw_thinking_field),
            "filtered_reasoning": filtered_reasoning,
            "failed_closed": failed_closed,
            "clean_text": clean_text,
        }
