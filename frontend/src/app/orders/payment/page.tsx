"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, CreditCard, RotateCcw, ShieldCheck, XCircle } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface OrderBrief {
  id: string;
  restaurant_name: string;
  status: string;
  total_amount: number;
}

interface PaymentRecord {
  id: string;
  order_id: string;
  provider: string;
  provider_intent_id: string;
  amount: number;
  currency: string;
  status: string;
  created_at: string;
}

interface RefundRecord {
  id: string;
  provider_refund_id: string;
  amount: number;
  status: string;
  reason: string;
}

interface PaymentLedger {
  order_id: string;
  order_total: number;
  payments: PaymentRecord[];
  refunds: RefundRecord[];
}

function PaymentConsoleInner() {
  const searchParams = useSearchParams();
  const initialOrder = searchParams.get("order_id") || "";
  const { token, notify } = useAuth();

  const [orders, setOrders] = useState<OrderBrief[]>([]);
  const [selectedOrderId, setSelectedOrderId] = useState(initialOrder);
  const [provider, setProvider] = useState("local_sandbox");
  const [capabilities, setCapabilities] = useState<Record<string, unknown> | null>(null);
  const [ledger, setLedger] = useState<PaymentLedger | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadLedger = useCallback(async (orderId: string) => {
    if (!token || !orderId) return;
    try {
      const data = await apiFetch<PaymentLedger>(`/api/v1/payments/orders/${orderId}`);
      setLedger(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load payment ledger");
    }
  }, [token]);

  useEffect(() => {
    apiFetch<Record<string, unknown>>("/api/v1/integrations/capabilities")
      .then(setCapabilities)
      .catch(() => null);
  }, []);

  useEffect(() => {
    if (!token) return;
    apiFetch<OrderBrief[]>("/api/v1/orders")
      .then((list) => {
        setOrders(list);
        if (!selectedOrderId && list.length > 0) {
          setSelectedOrderId(list[0].id);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load orders"));
  }, [token]);

  useEffect(() => {
    if (selectedOrderId && token) {
      loadLedger(selectedOrderId);
    }
  }, [selectedOrderId, token, loadLedger]);

  async function createIntent() {
    if (!selectedOrderId) return;
    setError(null);
    setBusy(true);
    try {
      const idemKey = `ui_pay_${selectedOrderId}_${Date.now()}`;
      const res = await fetch(
        `${(process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "")}/api/v1/payments/intents`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
            "Idempotency-Key": idemKey,
          },
          body: JSON.stringify({ order_id: selectedOrderId, provider }),
        }
      );
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to create payment intent");
      await loadLedger(selectedOrderId);
      notify(`Created sandbox payment intent ${data.provider_intent_id}`, "success");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Payment intent creation failed");
    } finally {
      setBusy(false);
    }
  }

  async function confirmPayment(paymentId: string, simulateFail: boolean) {
    setError(null);
    setBusy(true);
    try {
      await apiFetch(`/api/v1/payments/${paymentId}/confirm`, {
        method: "POST",
        body: { simulate_fail: simulateFail },
      });
      await loadLedger(selectedOrderId);
      notify(simulateFail ? "Simulated payment failure recorded." : "Sandbox payment captured cleanly.", simulateFail ? "error" : "success");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Payment action failed");
    } finally {
      setBusy(false);
    }
  }

  async function refundPayment(paymentId: string) {
    setError(null);
    setBusy(true);
    try {
      await apiFetch(`/api/v1/payments/${paymentId}/refund`, {
        method: "POST",
        body: { reason: "Customer refund requested via Payment Console" },
      });
      await loadLedger(selectedOrderId);
      notify("Sandbox refund issued and reconciled.", "success");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Refund failed");
    } finally {
      setBusy(false);
    }
  }

  const payCaps = (capabilities?.payments || {}) as Record<string, { mode?: string }>;

  return (
    <div className="max-w-4xl mx-auto flex flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <CreditCard className="w-6 h-6 text-brand-500" />
          Sandbox Payment & Refund Reconciliation
        </h1>
        <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
          Intent-based payment orchestration with Idempotency-Key deduplication, signed webhooks, and automatic refund reconciliation. Zero raw card details are ever collected or stored.
        </p>
      </div>

      <ErrorBanner message={error} />

      <div className="subtle-surface rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
          <span>
            <strong>Active Mode:</strong> Local Sandbox (HMAC webhook verification ready). External adapters: Stripe{" "}
            <span className="font-mono">({payCaps.stripe_test?.mode || "credentials_required"})</span>, Razorpay{" "}
            <span className="font-mono">({payCaps.razorpay_test?.mode || "credentials_required"})</span>.
          </span>
        </div>
      </div>

      {!token ? (
        <EmptyState
          title="Sign in to manage payments"
          description="Payment intents and refunds are strictly scoped to the owning user."
          action={
            <Link href="/auth" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
              Sign In
            </Link>
          }
        />
      ) : orders.length === 0 ? (
        <EmptyState
          title="No confirmed orders to pay for"
          description="Create a cart, generate an order preview, and place an order first."
          action={
            <Link href="/orders/preview" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
              Go to Checkout Preview
            </Link>
          }
        />
      ) : (
        <>
          <div className="card-surface rounded-2xl p-5 grid sm:grid-cols-3 gap-3 items-end text-xs">
            <label className="flex flex-col gap-1 font-medium sm:col-span-2">
              Select Order
              <select
                value={selectedOrderId}
                onChange={(e) => setSelectedOrderId(e.target.value)}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
              >
                {orders.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.restaurant_name} · ₹{o.total_amount} · {o.status} ({o.id.slice(0, 8)}...)
                  </option>
                ))}
              </select>
            </label>
            <div className="flex gap-2">
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-2.5 py-2 text-xs"
              >
                <option value="local_sandbox">local_sandbox</option>
                <option value="stripe_test">stripe_test</option>
                <option value="razorpay_test">razorpay_test</option>
              </select>
              <button
                type="button"
                disabled={busy || !selectedOrderId}
                onClick={createIntent}
                className="flex-1 px-3 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white font-semibold"
              >
                New Intent
              </button>
            </div>
          </div>

          {ledger && (
            <div className="flex flex-col gap-4">
              <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <h2 className="font-bold text-sm">Payment Intents for Order Total ₹{ledger.order_total}</h2>
                  <div className="flex gap-2 text-xs">
                    <Link href={`/orders/${ledger.order_id}`} className="text-brand-600 font-semibold hover:underline">
                      Track Order
                    </Link>
                    <Link href="/recovery" className="text-stone-500 font-semibold hover:underline">
                      Recovery Console
                    </Link>
                  </div>
                </div>

                {ledger.payments.length === 0 ? (
                  <p className="text-xs text-stone-500">No payment intents created yet for this order. Click New Intent above.</p>
                ) : (
                  <div className="flex flex-col gap-2.5">
                    {ledger.payments.map((p) => (
                      <div key={p.id} className="subtle-surface rounded-xl p-3.5 text-xs flex flex-wrap items-center justify-between gap-3">
                        <div>
                          <div className="font-mono text-[11px] text-stone-500">{p.provider_intent_id} ({p.provider})</div>
                          <div className="font-bold text-sm mt-0.5">
                            ₹{p.amount} {p.currency} · <span className="text-brand-600">{p.status}</span>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {p.status === "REQUIRES_PAYMENT" && (
                            <>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => confirmPayment(p.id, false)}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold"
                              >
                                <CheckCircle2 className="w-3.5 h-3.5" /> Confirm Capture
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => confirmPayment(p.id, true)}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-red-300 text-red-700 dark:text-red-300 font-semibold"
                              >
                                <XCircle className="w-3.5 h-3.5" /> Simulate Failure
                              </button>
                            </>
                          )}
                          {p.status === "CAPTURED" && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => refundPayment(p.id)}
                              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 dark:border-stone-700 font-semibold"
                            >
                              <RotateCcw className="w-3.5 h-3.5" /> Issue Sandbox Refund
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {ledger.refunds.length > 0 && (
                <div className="card-surface rounded-2xl p-5 flex flex-col gap-2">
                  <h3 className="font-bold text-sm">Reconciled Refunds ({ledger.refunds.length})</h3>
                  {ledger.refunds.map((r) => (
                    <div key={r.id} className="subtle-surface rounded-xl p-3 text-xs flex items-center justify-between">
                      <div>
                        <span className="font-mono text-[11px] text-stone-500">{r.provider_refund_id}</span>
                        <div className="font-semibold">₹{r.amount} — {r.reason}</div>
                      </div>
                      <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                        {r.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function OrderPaymentPage() {
  return (
    <AppShell showRightCart={false}>
      <Suspense fallback={<div className="card-surface rounded-2xl p-8 animate-pulse h-48" />}>
        <PaymentConsoleInner />
      </Suspense>
    </AppShell>
  );
}
