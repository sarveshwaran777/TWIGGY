"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, BarChart3, CheckCircle2, ShieldAlert } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface ObservabilityMetrics {
  uptime_seconds: number;
  request_volume: number;
  error_4xx_count: number;
  error_5xx_count: number;
  error_rate_percent: number;
  rate_limit_blocks: number;
  payment_failures: number;
  order_failures: number;
  latency_ms: { samples: number; p50: number; p95: number; p99: number };
}

interface AlertItem {
  severity: string;
  code: string;
  detail: string;
}

interface AnalyticsData {
  restaurant_count: number;
  dish_count: number;
  active_users: number;
  eval_users: number;
  orders_count: number;
  order_status_distribution: Record<string, number>;
  restaurant_availability: { open: number; closed: number };
  suspicious_restaurants_flagged: number;
  safety_blocks: number;
  safety_unknowns: number;
  recovery_cases: number;
  api_and_mcp_usage: { mcp_tool_calls: number; agent_events: number };
  observability?: ObservabilityMetrics;
  alerts?: AlertItem[];
}

interface TrustReviewCase {
  id: string;
  restaurant_id: string;
  reason: string;
  status: string;
  discrepancy_details: Record<string, unknown>;
  resolution_notes?: string | null;
  created_at: string;
}

const COLORS = ["#f97316", "#10b981", "#3b82f6", "#ef4444", "#a855f7"];

export default function AdminAnalyticsPage() {
  const { token, profile, notify } = useAuth();
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [reviews, setReviews] = useState<TrustReviewCase[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAdmin = useCallback(async () => {
    if (!token) return;
    setError(null);
    try {
      const [analytics, rev] = await Promise.all([
        apiFetch<AnalyticsData>("/api/v1/admin/analytics"),
        apiFetch<TrustReviewCase[]>("/api/v1/trust/reviews?status_filter=OPEN").catch(() => []),
      ]);
      setData(analytics);
      setReviews(rev);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load analytics");
    }
  }, [token]);

  useEffect(() => {
    loadAdmin();
  }, [loadAdmin]);

  async function resolveReview(caseId: string, nextStatus: "VERIFIED" | "RESTRICTED") {
    setBusyId(caseId);
    try {
      await apiFetch(`/api/v1/trust/reviews/${caseId}/resolve`, {
        method: "POST",
        body: { status: nextStatus, resolution_notes: `Reviewed in Admin Operations (${nextStatus})` },
      });
      notify(`Trust review marked ${nextStatus}.`, "success");
      await loadAdmin();
    } catch (e) {
      notify(e instanceof Error ? e.message : "Admin privileges required to resolve review cases", "error");
    } finally {
      setBusyId(null);
    }
  }

  const availData = data
    ? [
        { name: "Open", value: data.restaurant_availability.open },
        { name: "Closed", value: data.restaurant_availability.closed },
      ]
    : [];

  const statusData = data
    ? Object.entries(data.order_status_distribution).map(([status, count]) => ({ status, count }))
    : [];

  return (
    <AppShell showRightCart={false}>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <BarChart3 className="w-6 h-6 text-brand-500" />
            Admin Operations & Observability
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Live database metrics, API latency percentiles (p50/p95/p99), safety blocks, operational alerts, and restaurant trust review workflow.
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState title="Sign in required" description="Sign in to inspect live admin platform metrics." />
        ) : data && (
          <>
            {data.alerts && data.alerts.length > 0 && (
              <div className="flex flex-col gap-2">
                {data.alerts.map((a, idx) => (
                  <div
                    key={idx}
                    className={`rounded-xl border px-4 py-3 text-xs flex items-center gap-2 ${
                      a.severity === "CRITICAL" || a.severity === "WARNING"
                        ? "bg-amber-50 border-amber-200 text-amber-900 dark:bg-amber-950/50 dark:border-amber-800 dark:text-amber-200"
                        : "subtle-surface text-stone-700 dark:text-stone-300"
                    }`}
                  >
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>
                      <strong>[{a.severity}] {a.code}:</strong> {a.detail}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              {[
                { label: "Restaurants", value: data.restaurant_count, sub: `${data.suspicious_restaurants_flagged} injection-flagged` },
                { label: "Dishes", value: data.dish_count, sub: "Preserved IDs D0001-D3000" },
                { label: "Orders", value: data.orders_count, sub: `${data.recovery_cases} recovery cases` },
                { label: "Safety Blocks / Unknowns", value: `${data.safety_blocks} / ${data.safety_unknowns}`, sub: `${data.api_and_mcp_usage.mcp_tool_calls} MCP calls` },
              ].map((m) => (
                <div key={m.label} className="card-surface rounded-2xl p-4">
                  <div className="text-stone-400">{m.label}</div>
                  <div className="font-bold text-xl mt-1 text-brand-600">{m.value}</div>
                  <div className="text-[11px] text-stone-500 mt-0.5">{m.sub}</div>
                </div>
              ))}
            </div>

            {data.observability && (
              <div className="card-surface rounded-2xl p-5 flex flex-col gap-3 text-xs">
                <h2 className="font-bold text-sm">Measured Runtime Observability</h2>
                <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5">
                  <div className="subtle-surface rounded-xl p-3">
                    <div className="text-stone-400">Requests</div>
                    <div className="font-bold text-base mt-0.5">{data.observability.request_volume}</div>
                  </div>
                  <div className="subtle-surface rounded-xl p-3">
                    <div className="text-stone-400">Error Rate</div>
                    <div className="font-bold text-base mt-0.5">{data.observability.error_rate_percent}%</div>
                  </div>
                  <div className="subtle-surface rounded-xl p-3">
                    <div className="text-stone-400">Rate Limit 429s</div>
                    <div className="font-bold text-base mt-0.5">{data.observability.rate_limit_blocks}</div>
                  </div>
                  <div className="subtle-surface rounded-xl p-3">
                    <div className="text-stone-400">p50 Latency</div>
                    <div className="font-bold text-base mt-0.5">{data.observability.latency_ms.p50} ms</div>
                  </div>
                  <div className="subtle-surface rounded-xl p-3">
                    <div className="text-stone-400">p95 Latency</div>
                    <div className="font-bold text-base mt-0.5">{data.observability.latency_ms.p95} ms</div>
                  </div>
                  <div className="subtle-surface rounded-xl p-3">
                    <div className="text-stone-400">p99 Latency</div>
                    <div className="font-bold text-base mt-0.5">{data.observability.latency_ms.p99} ms</div>
                  </div>
                </div>
              </div>
            )}

            <div className="grid md:grid-cols-2 gap-5">
              <div className="card-surface rounded-2xl p-5">
                <h2 className="font-bold text-sm mb-4">Restaurant Availability</h2>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={availData} dataKey="value" nameKey="name" outerRadius={80} label>
                        {availData.map((_, i) => (
                          <Cell key={i} fill={COLORS[i % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="card-surface rounded-2xl p-5">
                <h2 className="font-bold text-sm mb-4">Order Status Distribution</h2>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={statusData.length ? statusData : [{ status: "NO_ORDERS", count: 0 }]}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                      <XAxis dataKey="status" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#f97316" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <h2 className="font-bold text-sm flex items-center gap-1.5">
                  <ShieldAlert className="w-4 h-4 text-brand-500" />
                  Open Restaurant Trust Human-Review Queue ({reviews.length})
                </h2>
                {!profile?.is_admin && (
                  <span className="text-[11px] text-amber-600 font-medium">
                    Resolution requires admin RBAC role
                  </span>
                )}
              </div>
              {reviews.length === 0 ? (
                <p className="text-xs text-stone-500">No open trust review cases.</p>
              ) : (
                <div className="flex flex-col gap-2">
                  {reviews.map((r) => (
                    <div key={r.id} className="subtle-surface rounded-xl p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-mono font-bold text-brand-600">{r.restaurant_id}</span> · <strong>{r.status}</strong>
                        <div className="text-stone-600 dark:text-stone-300 mt-0.5">{r.reason}</div>
                      </div>
                      {profile?.is_admin && (
                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={busyId === r.id}
                            onClick={() => resolveReview(r.id, "VERIFIED")}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold"
                          >
                            <CheckCircle2 className="w-3 h-3" /> Verify
                          </button>
                          <button
                            type="button"
                            disabled={busyId === r.id}
                            onClick={() => resolveReview(r.id, "RESTRICTED")}
                            className="px-2.5 py-1.5 rounded-lg bg-red-600 text-white font-semibold"
                          >
                            Restrict
                          </button>
                        </div>
                      )}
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
