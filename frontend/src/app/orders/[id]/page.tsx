"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, CreditCard, RefreshCw, Truck, XCircle } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface TrackingData {
  order_id: string;
  restaurant_name: string;
  status: string;
  eta_minutes: number;
  remaining_minutes: number;
  progress_percent: number;
  lifecycle_stages: string[];
  failure_reason?: string | null;
  events: Array<{ to_status: string; actor: string; message: string; created_at: string }>;
}

interface RecoveryResult {
  recovery_case_id: string;
  failure_cause: string;
  candidates: Array<{
    candidate_id: string;
    restaurant_name: string;
    dish_name: string;
    estimated_total: number;
    estimated_eta: number;
    price_delta: number;
    eta_delta: number;
    safety_status: string;
    explanation: string;
  }>;
}

export default function OrderTrackingPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { token, refreshCart, notify } = useAuth();
  const [tracking, setTracking] = useState<TrackingData | null>(null);
  const [recovery, setRecovery] = useState<RecoveryResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const tr = await apiFetch<TrackingData>(`/api/orders/${id}/tracking`);
      setTracking(tr);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load tracking");
    }
  }, [id, token]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [load]);

  async function cancelOrder() {
    setBusy(true);
    try {
      await apiFetch(`/api/orders/${id}/cancel`, { method: "POST", body: { reason: "Cancelled by user from tracking view" } });
      await load();
      notify("Order cancelled.", "info");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Cancel failed");
    } finally {
      setBusy(false);
    }
  }

  async function simulateFailure() {
    setBusy(true);
    try {
      await apiFetch(`/api/orders/${id}/simulate-failure`, {
        method: "POST",
        body: { reason: "Simulated Demo 05: Restaurant rejected order due to stockout" },
      });
      await load();
      notify("Simulated order rejection.", "info");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Simulation failed");
    } finally {
      setBusy(false);
    }
  }

  async function triggerRecovery() {
    setBusy(true);
    try {
      const rec = await apiFetch<RecoveryResult>(`/api/recovery/${id}`, { method: "POST", body: {} });
      setRecovery(rec);
      notify("Recovery candidates generated (requires explicit approval).", "success");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Recovery failed");
    } finally {
      setBusy(false);
    }
  }

  async function prepareRecovery(candidateId: string) {
    if (!recovery) return;
    setBusy(true);
    try {
      await apiFetch(`/api/recovery/cases/${recovery.recovery_case_id}/prepare-confirmation`, {
        method: "POST",
        body: { candidate_id: candidateId },
      });
      await refreshCart();
      notify("Recovery cart prepared. Confirm on checkout preview.", "success");
      router.push("/orders/preview");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to prepare replacement confirmation");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell>
      <div className="max-w-3xl mx-auto flex flex-col gap-5">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
              <Truck className="w-6 h-6 text-brand-500" />
              Live Order Tracking
            </h1>
            <div className="text-xs font-mono text-stone-400 mt-1">{id}</div>
          </div>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl subtle-surface text-xs font-semibold"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        <ErrorBanner message={error} />

        {tracking && (
          <div className="card-surface rounded-2xl p-6 flex flex-col gap-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-bold text-lg">{tracking.restaurant_name}</h2>
                <div className="text-xs text-stone-500">
                  Status: <strong>{tracking.status}</strong> · Remaining ETA: {tracking.remaining_minutes} min
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link
                  href={`/orders/payment?order_id=${id}`}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-brand-50 text-brand-700 dark:bg-brand-950/50 dark:text-brand-300 border border-brand-200 dark:border-brand-800 text-xs font-semibold"
                >
                  <CreditCard className="w-3.5 h-3.5" /> Sandbox Payment
                </Link>
                {!["DELIVERED", "CANCELLED", "FAILED", "OUT_FOR_DELIVERY"].includes(tracking.status) && (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={cancelOrder}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-stone-300 dark:border-stone-700 text-xs font-semibold"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Cancel
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={simulateFailure}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-amber-100 text-amber-900 text-xs font-semibold"
                    >
                      <AlertTriangle className="w-3.5 h-3.5" /> Simulate Failure (Demo 05)
                    </button>
                  </>
                )}
              </div>
            </div>

            {/* Lifecycle Progress */}
            <div className="grid grid-cols-5 gap-2">
              {tracking.lifecycle_stages.map((stage) => {
                const currentIdx = tracking.lifecycle_stages.indexOf(tracking.status);
                const stageIdx = tracking.lifecycle_stages.indexOf(stage);
                const active = currentIdx >= stageIdx && !["FAILED", "CANCELLED"].includes(tracking.status);
                return (
                  <div
                    key={stage}
                    className={`rounded-xl p-2.5 text-center text-[10px] font-bold border ${
                      active
                        ? "bg-brand-50 border-brand-400 text-brand-700 dark:bg-brand-950/50 dark:text-brand-300"
                        : "subtle-surface text-stone-400"
                    }`}
                  >
                    {stage.replace(/_/g, " ")}
                  </div>
                );
              })}
            </div>

            {tracking.status === "FAILED" && (
              <div className="rounded-xl bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-900 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="text-xs text-red-800 dark:text-red-200">
                  <strong>Order Failed:</strong> {tracking.failure_reason || "Merchant unavailable"}
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={triggerRecovery}
                  className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold shrink-0"
                >
                  Run Autonomous Recovery (Innovation 09)
                </button>
              </div>
            )}

            <div className="border-t border-stone-200 dark:border-stone-800 pt-4">
              <div className="text-xs font-bold mb-2">Event Log</div>
              <div className="flex flex-col gap-2">
                {tracking.events.map((ev, idx) => (
                  <div key={idx} className="text-xs flex items-start justify-between gap-2 border-b last:border-0 border-stone-100 dark:border-stone-900 pb-1.5">
                    <div>
                      <span className="font-semibold text-brand-600">{ev.to_status}</span>: {ev.message}
                    </div>
                    <span className="text-[11px] text-stone-400 shrink-0">{ev.actor}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {recovery && (
          <div className="card-surface rounded-2xl p-6 flex flex-col gap-4 border-2 border-brand-400">
            <div>
              <h3 className="font-bold text-base">Goal-Preserving Recovery Candidates</h3>
              <p className="text-xs text-stone-500 mt-0.5">
                Original diet and allergen restrictions preserved. No replacement order is ever placed automatically.
              </p>
            </div>
            <div className="grid sm:grid-cols-2 gap-3">
              {recovery.candidates.map((c) => (
                <div key={c.candidate_id} className="subtle-surface rounded-xl p-4 flex flex-col justify-between gap-3 text-xs">
                  <div>
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-sm">{c.dish_name}</span>
                      <SafetyBadge status={c.safety_status} />
                    </div>
                    <div className="text-stone-500 mt-0.5">{c.restaurant_name}</div>
                    <p className="text-[11px] mt-2">{c.explanation}</p>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => prepareRecovery(c.candidate_id)}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-600 text-white font-semibold"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Review & Preview Replacement
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
