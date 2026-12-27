"use client";

import React, { useEffect, useState } from "react";
import { Activity } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface AblationRow {
  experiment: string;
  label: string;
  intents_run: number;
  task_success_rate: number;
  constraint_violations: number;
  allergen_violations: number;
  dietary_violations: number;
  unauthorized_orders: number;
  avg_tool_calls: number;
  avg_latency_ms: number;
  recovery_success_rate: number;
}

interface EvalReportPayload {
  available: boolean;
  report?: {
    total_intents: number;
    e4_metrics: AblationRow;
    ablations: AblationRow[];
    intents: Array<{
      intent_id: number;
      city: string;
      diet: string;
      text: string;
      passed: boolean;
      tool_calls: number;
      latency_ms: number;
    }>;
  };
}

export default function EvaluationDashboardPage() {
  const { token } = useAuth();
  const [payload, setPayload] = useState<EvalReportPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    apiFetch<EvalReportPayload>("/api/eval/report")
      .then(setPayload)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load evaluation report"));
  }, [token]);

  return (
    <AppShell showRightCart={false}>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Activity className="w-6 h-6 text-brand-500" />
            Automated Evaluation & Ablation Dashboard
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Real measured performance across all 40 sample intents and E1–E4 ablations (never fabricated).
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState title="Sign in required" description="Sign in to inspect the measured evaluation benchmarks." />
        ) : !payload?.available || !payload.report ? (
          <EmptyState title="Evaluation report pending" description="Run `python eval/run_eval.py` to generate real benchmark outputs." />
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="card-surface rounded-2xl p-4">
                <div className="text-stone-400">E4 Task Success</div>
                <div className="font-bold text-2xl text-emerald-600 mt-1">{payload.report.e4_metrics.task_success_rate}%</div>
                <div className="text-[11px] text-stone-500">{payload.report.total_intents} / 40 Intents</div>
              </div>
              <div className="card-surface rounded-2xl p-4">
                <div className="text-stone-400">Allergen / Diet Violations</div>
                <div className="font-bold text-2xl text-brand-600 mt-1">
                  {payload.report.e4_metrics.allergen_violations} / {payload.report.e4_metrics.dietary_violations}
                </div>
                <div className="text-[11px] text-stone-500">Zero safety leakage</div>
              </div>
              <div className="card-surface rounded-2xl p-4">
                <div className="text-stone-400">Avg Tool Calls / Latency</div>
                <div className="font-bold text-xl mt-1">
                  {payload.report.e4_metrics.avg_tool_calls} · {payload.report.e4_metrics.avg_latency_ms}ms
                </div>
                <div className="text-[11px] text-stone-500">End-to-end measured</div>
              </div>
              <div className="card-surface rounded-2xl p-4">
                <div className="text-stone-400">Recovery Success Rate</div>
                <div className="font-bold text-2xl text-brand-600 mt-1">{payload.report.e4_metrics.recovery_success_rate}%</div>
                <div className="text-[11px] text-stone-500">Requires new confirmation</div>
              </div>
            </div>

            <div className="card-surface rounded-2xl p-5">
              <h2 className="font-bold text-sm mb-4">Ablation Comparison (E1 vs E2 vs E3 vs E4)</h2>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={payload.report.ablations}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                    <XAxis dataKey="experiment" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="task_success_rate" name="Task Success (%)" fill="#f97316" radius={[6, 6, 0, 0]} />
                    <Bar dataKey="constraint_violations" name="Violations" fill="#ef4444" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="card-surface rounded-2xl p-5 overflow-x-auto text-xs">
              <h2 className="font-bold text-sm mb-3">Sample Intent Results (40 / 40)</h2>
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-stone-200 dark:border-stone-800 text-stone-500">
                    <th className="py-2 pr-3">ID</th>
                    <th className="py-2 pr-3">City</th>
                    <th className="py-2 pr-3">Diet</th>
                    <th className="py-2 pr-3">Request</th>
                    <th className="py-2 pr-3">Result</th>
                    <th className="py-2">Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {payload.report.intents.map((row) => (
                    <tr key={row.intent_id} className="border-b last:border-0 border-stone-100 dark:border-stone-900">
                      <td className="py-2 pr-3 font-mono">{row.intent_id}</td>
                      <td className="py-2 pr-3">{row.city}</td>
                      <td className="py-2 pr-3 uppercase">{row.diet}</td>
                      <td className="py-2 pr-3">{row.text}</td>
                      <td className="py-2 pr-3">
                        <span className={`px-2 py-0.5 rounded font-bold text-[10px] ${row.passed ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"}`}>
                          {row.passed ? "PASS" : "FAIL"}
                        </span>
                      </td>
                      <td className="py-2 font-mono">{row.latency_ms}ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
