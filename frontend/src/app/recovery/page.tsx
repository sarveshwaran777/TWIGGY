"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface OrderItemSummary {
  id: string;
  restaurant_name: string;
  status: string;
  total_amount: number;
  eta_minutes: number;
  delivery_city: string;
  failure_reason?: string | null;
}

interface RecoveryCandidate {
  candidate_id: string;
  restaurant_name: string;
  dish_name: string;
  estimated_total: number;
  estimated_eta: number;
  price_delta: number;
  eta_delta: number;
  safety_status: string;
  explanation: string;
}

interface RecoveryCaseResponse {
  recovery_case_id: string;
  order_id: string;
  failure_cause: string;
  failure_classification?: string;
  auto_placed: boolean;
  candidates: RecoveryCandidate[];
}

export default function RecoveryCenterPage() {
  const router = useRouter();
  const { token, refreshCart, notify } = useAuth();
  const [orders, setOrders] = useState<OrderItemSummary[]>([]);
  const [activeOrderId, setActiveOrderId] = useState<string | null>(null);
  const [recovery, setRecovery] = useState<RecoveryCaseResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    if (!token) return;
    try {
      const data = await apiFetch<OrderItemSummary[]>("/api/v1/orders");
      setOrders(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load orders");
    }
  }, [token]);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  async function simulateFailureAndRecover(orderId: string) {
    setError(null);
    setBusy(true);
    try {
      await apiFetch(`/api/v1/orders/${orderId}/simulate-failure`, {
        method: "POST",
        body: { reason: "Merchant stockout reported during dispatch" },
      });
      await loadOrders();
      await runRecovery(orderId);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Simulation or recovery failed");
    } finally {
      setBusy(false);
    }
  }

  async function runRecovery(orderId: string) {
    setError(null);
    setBusy(true);
    setActiveOrderId(orderId);
    try {
      const res = await apiFetch<RecoveryCaseResponse>(`/api/v1/recovery/${orderId}`, {
        method: "POST",
        body: {},
      });
      setRecovery(res);
      notify(`Failure classified (${res.failure_classification || "GENERAL"}). Review safe candidates below.`, "info");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Recovery analysis failed");
    } finally {
      setBusy(false);
    }
  }

  async function prepareReplacement(candidateId: string) {
    if (!recovery) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/api/v1/recovery/cases/${recovery.recovery_case_id}/prepare-confirmation`, {
        method: "POST",
        body: { candidate_id: candidateId },
      });
      await refreshCart();
      notify("Replacement cart prepared. Explicit Stage-1 & Stage-2 confirmation required.", "success");
      router.push("/orders/preview");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to prepare replacement");
    } finally {
      setBusy(false);
    }
  }

  const failedOrders = orders.filter((o) => o.status === "FAILED");
  const recoverableActive = orders.filter((o) => !["FAILED", "DELIVERED", "CANCELLED"].includes(o.status));

  return (
    <AppShell>
      <div className="max-w-4xl mx-auto flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <RefreshCw className="w-6 h-6 text-brand-500" />
            Autonomous Order Recovery Center (Innovation 09)
          </h1>
          <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
            Classifies merchant/delivery/payment failures, searches constraint-preserving replacements, and prepares a fresh preview. Replacement orders are NEVER placed automatically.
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState
            title="Sign in to inspect recovery workflows"
            description="Recovery cases belong strictly to authenticated order owners."
            action={
              <Link href="/auth" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                Sign In
              </Link>
            }
          />
        ) : orders.length === 0 ? (
          <EmptyState
            title="No orders available for recovery"
            description="Place a test order or ask Genie to build a cart so you can exercise failed-order recovery."
            action={
              <Link href="/genie" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                Open Genie
              </Link>
            }
          />
        ) : (
          <>
            <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
              <h2 className="font-bold text-sm flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4 text-red-500" />
                Failed Orders Requiring Recovery ({failedOrders.length})
              </h2>
              {failedOrders.length === 0 ? (
                <p className="text-xs text-stone-500">
                  No failed orders right now. You can simulate a failure on an active order below to test recovery.
                </p>
              ) : (
                <div className="flex flex-col gap-2.5">
                  {failedOrders.map((o) => (
                    <div key={o.id} className="subtle-surface rounded-xl p-3.5 text-xs flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="font-bold text-sm">{o.restaurant_name} · ₹{o.total_amount}</div>
                        <div className="text-red-600 dark:text-red-400 mt-0.5">{o.failure_reason || "Order failed"}</div>
                      </div>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => runRecovery(o.id)}
                        className="px-4 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white font-semibold"
                      >
                        Find Safe Replacements
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {recoverableActive.length > 0 && (
              <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
                <h2 className="font-bold text-sm">Active Orders (Test Demo 05 Simulation)</h2>
                <div className="flex flex-col gap-2">
                  {recoverableActive.map((o) => (
                    <div key={o.id} className="subtle-surface rounded-xl p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-bold">{o.restaurant_name}</span> · ₹{o.total_amount} · <span className="text-brand-600">{o.status}</span>
                      </div>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => simulateFailureAndRecover(o.id)}
                        className="px-3 py-1.5 rounded-lg bg-amber-100 text-amber-900 font-semibold"
                      >
                        Simulate Rejection & Recover
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {recovery && (
              <div className="card-surface rounded-2xl p-6 border-2 border-brand-400 flex flex-col gap-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-mono text-stone-400">
                      Case {recovery.recovery_case_id.slice(0, 8)} · Order {activeOrderId?.slice(0, 8)}
                    </div>
                    <h3 className="font-bold text-base mt-0.5">Goal-Preserving Recovery Plan</h3>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 text-xs font-bold">
                    {recovery.failure_classification || "DETECTED"}
                  </span>
                </div>

                <div className="rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 p-3 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 shrink-0" />
                  <span>
                    Cause: <strong>{recovery.failure_cause}</strong>. Original diet & allergen constraints preserved; auto-placement is permanently disabled.
                  </span>
                </div>

                <div className="grid sm:grid-cols-2 gap-3">
                  {recovery.candidates.map((c) => (
                    <div key={c.candidate_id} className="subtle-surface rounded-xl p-4 flex flex-col justify-between gap-3 text-xs">
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-bold text-sm">{c.dish_name}</span>
                          <SafetyBadge status={c.safety_status} />
                        </div>
                        <div className="text-stone-500 mt-0.5">{c.restaurant_name} · ~₹{c.estimated_total} · {c.estimated_eta}m</div>
                        <p className="text-[11px] text-stone-600 dark:text-stone-300 mt-2">{c.explanation}</p>
                      </div>
                      <button
                        type="button"
                        disabled={busy || c.safety_status === "BLOCKED"}
                        onClick={() => prepareReplacement(c.candidate_id)}
                        className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white font-semibold"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Review & Confirm Replacement
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
