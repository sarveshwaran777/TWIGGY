"use client";

import React, { useEffect, useState } from "react";
import { RefreshCw, Terminal } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner } from "@/components/ui";
import { apiFetch, MCP_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface DevStatus {
  auth_status: { authenticated: boolean; user_id: string; is_eval_user: boolean };
  backend_health: { status: string; dialect: string };
  mcp_endpoint: { path: string; transport: string; auth_scheme: string; tools: string[] };
  metrics: { active_mcp_sessions: number; recorded_tool_calls: number; error_count: number; avg_latency_ms: number };
  tool_call_history: Array<{
    id: string;
    tool_name: string;
    status: string;
    latency_ms: number;
    request_summary: Record<string, unknown>;
    response_summary: Record<string, unknown>;
    created_at: string;
  }>;
  audit_logs: Array<{ id: string; action: string; resource_type: string; outcome: string; created_at: string }>;
}

export default function DeveloperConsolePage() {
  const { token } = useAuth();
  const [data, setData] = useState<DevStatus | null>(null);
  const [mcpHealth, setMcpHealth] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    setError(null);
    try {
      const mcpBase = MCP_URL.replace(/\/mcp$/, "");
      fetch(`${mcpBase}/health`).then((r) => r.json()).then(setMcpHealth).catch(() => setMcpHealth({ status: "offline" }));
      if (token) {
        const res = await apiFetch<DevStatus>("/api/developer/status");
        setData(res);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to fetch developer status");
    }
  }

  useEffect(() => {
    refresh();
  }, [token]);

  return (
    <AppShell showRightCart={false}>
      <div className="flex flex-col gap-5">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
              <Terminal className="w-6 h-6 text-brand-500" />
              Developer Console
            </h1>
            <p className="text-xs text-stone-500 mt-1">
              Real-time MCP server diagnostics, tool schemas, secret-redacted call history, and latency telemetry.
            </p>
          </div>
          <button type="button" onClick={refresh} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl subtle-surface text-xs font-semibold">
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        <ErrorBanner message={error} />

        <div className="grid sm:grid-cols-4 gap-3 text-xs">
          <div className="card-surface rounded-2xl p-4">
            <div className="text-stone-400">MCP Endpoint</div>
            <div className="font-bold text-sm mt-1">{mcpHealth?.status === "ok" ? "ONLINE" : "CHECK /mcp"}</div>
            <div className="font-mono text-[10px] text-stone-500 mt-1 truncate">{MCP_URL}</div>
          </div>
          <div className="card-surface rounded-2xl p-4">
            <div className="text-stone-400">Database Engine</div>
            <div className="font-bold text-sm mt-1 uppercase">{data?.backend_health.dialect || "N/A"}</div>
            <div className="text-[11px] text-emerald-600 mt-1">{data?.backend_health.status || "Auth required"}</div>
          </div>
          <div className="card-surface rounded-2xl p-4">
            <div className="text-stone-400">Recorded Tool Calls</div>
            <div className="font-bold text-lg mt-1">{data?.metrics.recorded_tool_calls ?? 0}</div>
            <div className="text-[11px] text-stone-500">Errors: {data?.metrics.error_count ?? 0}</div>
          </div>
          <div className="card-surface rounded-2xl p-4">
            <div className="text-stone-400">Mean MCP Latency</div>
            <div className="font-bold text-lg mt-1">{data?.metrics.avg_latency_ms ?? 0} ms</div>
            <div className="text-[11px] text-stone-500">Active Sessions: {data?.metrics.active_mcp_sessions ?? 0}</div>
          </div>
        </div>

        {data && (
          <>
            <div className="card-surface rounded-2xl p-5 text-xs">
              <h2 className="font-bold text-sm mb-3">Registered Mandatory MCP Tools (8)</h2>
              <div className="flex flex-wrap gap-2">
                {data.mcp_endpoint.tools.map((t) => (
                  <span key={t} className="px-3 py-1 rounded-lg subtle-surface font-mono font-semibold">
                    {t}
                  </span>
                ))}
              </div>
            </div>

            <div className="card-surface rounded-2xl p-5 text-xs">
              <h2 className="font-bold text-sm mb-3">MCP Tool-Call History (Secrets Redacted)</h2>
              {data.tool_call_history.length === 0 ? (
                <div className="text-stone-500">No MCP tool calls recorded for this user yet.</div>
              ) : (
                <div className="flex flex-col gap-2">
                  {data.tool_call_history.map((tc) => (
                    <div key={tc.id} className="subtle-surface rounded-xl p-3 flex flex-col gap-1">
                      <div className="flex justify-between font-semibold">
                        <span className="font-mono text-brand-600">{tc.tool_name}</span>
                        <span>{tc.status} · {tc.latency_ms}ms</span>
                      </div>
                      <div className="font-mono text-[11px] text-stone-500 truncate">
                        Req: {JSON.stringify(tc.request_summary)} → Res: {JSON.stringify(tc.response_summary)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
