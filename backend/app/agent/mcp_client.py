from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict, List, Optional

import httpx

from app.agent.config import agent_settings


class McpClientError(RuntimeError):
    """Base error raised for MCP Streamable HTTP communication failures."""


class McpUnavailableError(McpClientError):
    """Raised when the remote MCP server is unreachable, timed out, or rate-limited."""


class McpAuthError(McpClientError):
    """Raised when MCP rejects the user's Bearer authentication token or session ownership."""


class McpToolExecutionError(McpClientError):
    """Raised when an MCP tool call fails, returns invalid output, or exceeds size bounds."""


class McpStreamableHttpClient:
    """Authenticated Streamable HTTP MCP client talking to the existing TypeScript MCP server (/mcp)."""

    def __init__(
        self,
        mcp_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        max_response_bytes: Optional[int] = None,
        client_name: str = "twiggy-genie-agent",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.mcp_url = (mcp_url or agent_settings.MCP_SERVER_URL).rstrip("/")
        self.timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else agent_settings.MCP_TOOL_TIMEOUT_SECONDS
        )
        self.max_response_bytes = int(
            max_response_bytes if max_response_bytes is not None else agent_settings.MCP_MAX_RESPONSE_BYTES
        )
        self.client_name = client_name
        self._transport = transport
        self._clients_by_loop: Dict[int, httpx.AsyncClient] = {}
        self._req_seq = 0

    def _next_id(self) -> int:
        self._req_seq += 1
        return self._req_seq

    def _get_client(self) -> httpx.AsyncClient:
        loop_id = id(asyncio.get_running_loop())
        client = self._clients_by_loop.get(loop_id)
        if client is None or client.is_closed:
            kwargs: Dict[str, Any] = {
                "timeout": httpx.Timeout(self.timeout_seconds, connect=3.0, read=self.timeout_seconds, write=10.0),
                "limits": httpx.Limits(max_connections=20, max_keepalive_connections=10),
            }
            if "127.0.0.1" in self.mcp_url or "localhost" in self.mcp_url:
                kwargs["trust_env"] = False
            if self._transport is not None:
                kwargs["transport"] = self._transport
            client = httpx.AsyncClient(**kwargs)
            self._clients_by_loop[loop_id] = client
        return client

    async def aclose(self) -> None:
        for client in list(self._clients_by_loop.values()):
            if not client.is_closed:
                await client.aclose()
        self._clients_by_loop.clear()

    def _health_url(self) -> str:
        if self.mcp_url.endswith("/mcp"):
            return f"{self.mcp_url[:-4]}/health"
        return f"{self.mcp_url}/health"

    async def check_health(self) -> Dict[str, Any]:
        t0 = time.perf_counter()
        client = self._get_client()
        try:
            resp = await client.get(self._health_url(), timeout=3.0)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            if resp.status_code != 200:
                return {"available": False, "latency_ms": ms}
            data = resp.json()
            return {
                "available": data.get("status") == "ok",
                "tool_version": data.get("tool_version"),
                "latency_ms": ms,
            }
        except Exception:
            return {"available": False, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}

    def _build_headers(self, token: str, session_id: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "x-mcp-client": self.client_name,
        }
        if session_id:
            headers["mcp-session-id"] = session_id
        return headers

    def _parse_jsonrpc_response(self, resp: httpx.Response, expected_id: int) -> Dict[str, Any]:
        if len(resp.content) > self.max_response_bytes:
            raise McpToolExecutionError(
                f"MCP tool response ({len(resp.content)} bytes) exceeded limit ({self.max_response_bytes} bytes)"
            )

        if resp.status_code in {401, 403}:
            raise McpAuthError(f"MCP authentication/authorization failed (HTTP {resp.status_code})")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise McpUnavailableError(f"MCP server unavailable or rate-limited (HTTP {resp.status_code})")
        if resp.status_code >= 400:
            raise McpToolExecutionError(f"MCP request rejected (HTTP {resp.status_code})")

        ctype = (resp.headers.get("content-type") or "").lower()
        payload: Optional[Dict[str, Any]] = None

        if "text/event-stream" in ctype:
            raw_text = resp.text
            for line in raw_text.splitlines():
                trimmed = line.strip()
                if not trimmed.startswith("data:"):
                    continue
                data_str = trimmed[len("data:") :].strip()
                if not data_str:
                    continue
                try:
                    candidate = json.loads(data_str)
                except ValueError as exc:
                    raise McpToolExecutionError("Malformed JSON inside MCP SSE stream") from exc
                if isinstance(candidate, dict):
                    if candidate.get("id") == expected_id or ("result" in candidate or "error" in candidate):
                        payload = candidate
                        if candidate.get("id") == expected_id:
                            break
        else:
            try:
                parsed = resp.json()
            except ValueError as exc:
                raise McpToolExecutionError("Malformed non-JSON response from MCP server") from exc
            if isinstance(parsed, dict):
                payload = parsed

        if not isinstance(payload, dict):
            raise McpToolExecutionError("Invalid JSON-RPC response payload from MCP server")

        if payload.get("error"):
            err = payload["error"]
            code = err.get("code") if isinstance(err, dict) else None
            msg = err.get("message") if isinstance(err, dict) else str(err)
            if code in {-32001, -32003}:
                raise McpAuthError(str(msg or "Unauthorized MCP session"))
            if code == -32029:
                raise McpUnavailableError(str(msg or "MCP rate limit exceeded"))
            raise McpToolExecutionError(f"MCP JSON-RPC error: {msg}")

        return payload

    async def _post_rpc(
        self,
        token: str,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        is_notification: bool = False,
    ) -> tuple[Optional[Dict[str, Any]], Optional[str]]:
        client = self._get_client()
        req_id = None if is_notification else self._next_id()
        body: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if req_id is not None:
            body["id"] = req_id
        if params is not None:
            body["params"] = params

        try:
            resp = await client.post(
                self.mcp_url,
                headers=self._build_headers(token, session_id=session_id),
                json=body,
            )
        except (httpx.ConnectError, httpx.NetworkError) as exc:
            raise McpUnavailableError(f"MCP server unreachable: {type(exc).__name__}") from exc
        except httpx.TimeoutException as exc:
            raise McpUnavailableError(f"MCP server timed out after {self.timeout_seconds}s") from exc
        except httpx.HTTPError as exc:
            raise McpUnavailableError(f"MCP HTTP transport error: {type(exc).__name__}") from exc

        new_sid = resp.headers.get("mcp-session-id") or session_id
        if is_notification:
            if resp.status_code in {401, 403}:
                raise McpAuthError(f"MCP notification rejected (HTTP {resp.status_code})")
            return None, new_sid

        parsed = self._parse_jsonrpc_response(resp, expected_id=req_id)  # type: ignore[arg-type]
        return parsed, new_sid

    async def _open_session(self, token: str) -> Optional[str]:
        _, sid = await self._post_rpc(
            token=token,
            method="initialize",
            params={
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": self.client_name, "version": "1.0.0"},
            },
        )
        if sid:
            await self._post_rpc(
                token=token,
                method="notifications/initialized",
                session_id=sid,
                is_notification=True,
            )
        return sid

    async def _close_session(self, token: str, session_id: Optional[str]) -> None:
        if not session_id:
            return
        client = self._get_client()
        try:
            await client.delete(
                self.mcp_url,
                headers=self._build_headers(token, session_id=session_id),
                timeout=2.0,
            )
        except Exception:
            pass

    async def list_tools(self, token: str) -> List[Dict[str, Any]]:
        if not token or not token.strip():
            raise McpAuthError("Authenticated Bearer token required for MCP access")
        sid = await self._open_session(token)
        try:
            rpc, _ = await self._post_rpc(token=token, method="tools/list", params={}, session_id=sid)
            assert rpc is not None
            result = rpc.get("result")
            if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
                raise McpToolExecutionError("Malformed tools/list result from MCP server")
            return [t for t in result["tools"] if isinstance(t, dict)]
        finally:
            await self._close_session(token, sid)

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        token: str,
    ) -> Dict[str, Any]:
        if not token or not token.strip():
            raise McpAuthError("Authenticated Bearer token required for MCP tool execution")
        sid = await self._open_session(token)
        try:
            rpc, _ = await self._post_rpc(
                token=token,
                method="tools/call",
                params={"name": tool_name, "arguments": arguments},
                session_id=sid,
            )
            assert rpc is not None
            result = rpc.get("result")
            if not isinstance(result, dict):
                raise McpToolExecutionError("Malformed tools/call result from MCP server")

            if result.get("isError"):
                msg = ""
                content = result.get("content")
                if isinstance(content, list) and content and isinstance(content[0], dict):
                    msg = str(content[0].get("text") or "")
                raise McpToolExecutionError(msg or f"MCP tool '{tool_name}' reported execution error")

            structured = result.get("structuredContent")
            if isinstance(structured, dict):
                return structured

            content = result.get("content")
            if isinstance(content, list) and content and isinstance(content[0], dict):
                raw_text = content[0].get("text")
                if isinstance(raw_text, str) and raw_text.strip():
                    try:
                        parsed = json.loads(raw_text)
                        if isinstance(parsed, dict):
                            return parsed
                    except ValueError as exc:
                        raise McpToolExecutionError(
                            f"MCP tool '{tool_name}' returned non-JSON text payload"
                        ) from exc

            raise McpToolExecutionError(f"MCP tool '{tool_name}' returned empty or invalid structuredContent")
        finally:
            await self._close_session(token, sid)


mcp_client = McpStreamableHttpClient()
