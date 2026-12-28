"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, Lock, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface PreviewData {
  confirmation_id: string;
  restaurant_name: string;
  cart_hash: string;
  subtotal: number;
  tax_amount?: number;
  delivery_fee: number;
  discount_amount: number;
  total_amount: number;
  eta_minutes: number;
  delivery_address: string;
  delivery_city: string;
  safety_status: string;
  cross_contamination_status: string;
  requires_high_value_ack: boolean;
  expires_at: string;
  disclaimer: string;
}

export default function OrderPreviewPage() {
  const router = useRouter();
  const { profile, cart, refreshCart, notify } = useAuth();
  const [address, setAddress] = useState(profile?.address_line || "");
  const [promoCode, setPromoCode] = useState("");
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [approved, setApproved] = useState(false);
  const [highValueApproved, setHighValueApproved] = useState(false);
  const [ackUnknown, setAckUnknown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function generatePreview(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch<PreviewData>("/api/orders/preview", {
        method: "POST",
        body: {
          delivery_address: address || undefined,
          promo_code: promoCode || undefined,
          acknowledge_unknown_allergen: ackUnknown,
        },
      });
      setPreview(res);
      setApproved(false);
      setHighValueApproved(false);
      notify("Signed order confirmation generated.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview generation failed");
    } finally {
      setBusy(false);
    }
  }

  async function handlePlaceOrder(goToPayment = false) {
    if (!preview) return;
    setError(null);
    setBusy(true);
    try {
      const order = await apiFetch<{ id: string }>("/api/v1/orders", {
        method: "POST",
        body: {
          confirmation_id: preview.confirmation_id,
          approved,
          high_value_approved: highValueApproved,
          acknowledge_unknown_allergen: ackUnknown,
        },
      });
      await refreshCart();
      notify("Order placed atomically!", "success");
      router.push(goToPayment ? `/orders/payment?order_id=${order.id}` : `/orders/${order.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order placement failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell showRightCart={false}>
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        <div>
          <div className="eyebrow">Checkout</div>
          <h1 className="page-title mt-2 flex items-center gap-2.5">
            <Lock className="h-6 w-6 text-brand-500" />
            Two-Stage Order Preview &amp; Confirmation
          </h1>
          <p className="page-subtitle">
            Stage 1 binds an HMAC-SHA256 confirmation ID to your exact cart hash. Any cart modification invalidates the preview.
          </p>
        </div>

        <ErrorBanner message={error} />

        <form onSubmit={generatePreview} className="card-surface flex flex-col gap-4 rounded-2xl p-5 sm:p-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="field-label">
              Delivery address
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder={profile?.address_line || "Use profile address"}
                className="input-field"
              />
            </label>
            <label className="field-label">
              Promo code (optional: GENIE15, FREEDEL, FLAT50)
              <input
                type="text"
                value={promoCode}
                onChange={(e) => setPromoCode(e.target.value)}
                placeholder="e.g. GENIE15"
                className="input-field"
              />
            </label>
          </div>
          {cart?.safety_status === "UNKNOWN" && (
            <label className="flex items-center gap-2 text-xs font-medium text-amber-700 dark:text-amber-300">
              <input type="checkbox" checked={ackUnknown} onChange={(e) => setAckUnknown(e.target.checked)} />
              Acknowledge missing declared allergen evidence (UNKNOWN safety state).
            </label>
          )}
          <button
            type="submit"
            disabled={busy || !cart || cart.items.length === 0}
            className="btn-primary self-start"
          >
            {busy ? "Generating preview..." : "Generate Stage-1 preview & confirmation ID"}
          </button>
        </form>

        {preview && (
          <div className="card-surface flex flex-col gap-5 rounded-3xl border-brand-300/70 p-6 sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-stone-100 pb-4 dark:border-stone-800">
              <div>
                <div className="font-mono text-[11px] text-stone-400">Confirmation: {preview.confirmation_id}</div>
                <h2 className="mt-1 font-display text-2xl font-semibold tracking-tight">{preview.restaurant_name}</h2>
              </div>
              <SafetyBadge status={preview.safety_status} />
            </div>

            <div className="subtle-surface grid gap-2.5 rounded-2xl p-4 text-xs sm:grid-cols-2">
              <div>
                <span className="text-stone-500">Delivery city:</span> <strong>{preview.delivery_city}</strong>
              </div>
              <div>
                <span className="text-stone-500">Estimated ETA:</span> <strong>{preview.eta_minutes} minutes</strong>
              </div>
              <div className="sm:col-span-2">
                <span className="text-stone-500">Address:</span> <strong>{preview.delivery_address}</strong>
              </div>
              <div className="truncate font-mono text-[10px] text-stone-500 sm:col-span-2">
                Cart hash: {preview.cart_hash}
              </div>
            </div>

            <div className="flex flex-col gap-2 text-sm">
              <div className="flex justify-between text-stone-600 dark:text-stone-300"><span>Subtotal</span><span className="tabular-nums">₹{preview.subtotal}</span></div>
              <div className="flex justify-between text-stone-600 dark:text-stone-300"><span>GST / taxes (5%)</span><span className="tabular-nums">₹{preview.tax_amount ?? 0}</span></div>
              <div className="flex justify-between text-stone-600 dark:text-stone-300"><span>Delivery fee</span><span className="tabular-nums">₹{preview.delivery_fee}</span></div>
              <div className="flex justify-between text-emerald-600 dark:text-emerald-400"><span>Promo discount</span><span className="tabular-nums">-₹{preview.discount_amount}</span></div>
              <div className="mt-1 flex justify-between border-t border-dashed border-stone-200 pt-3 text-base font-bold dark:border-stone-800">
                <span>Total payable</span>
                <span className="tabular-nums">₹{preview.total_amount}</span>
              </div>
            </div>

            <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs leading-relaxed text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{preview.disclaimer}</span>
            </div>

            <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-stone-200 bg-stone-50/70 p-3.5 text-xs font-semibold dark:border-stone-800 dark:bg-stone-900/40">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 accent-emerald-600"
                checked={approved}
                onChange={(e) => setApproved(e.target.checked)}
              />
              <span>I explicitly approve placing this order with {preview.restaurant_name} for ₹{preview.total_amount}.</span>
            </label>

            {preview.requires_high_value_ack && (
              <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-xs font-semibold text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
                <input
                  type="checkbox"
                  className="mt-0.5 h-4 w-4 accent-rose-600"
                  checked={highValueApproved}
                  onChange={(e) => setHighValueApproved(e.target.checked)}
                />
                <span>HIGH-VALUE SAFETY GATE: I additionally confirm this order exceeds ₹2,000.</span>
              </label>
            )}

            <div className="grid gap-3 sm:grid-cols-2">
              <button
                type="button"
                disabled={busy || !approved || (preview.requires_high_value_ack && !highValueApproved)}
                onClick={() => handlePlaceOrder(false)}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <CheckCircle2 className="h-4 w-4" />
                {busy ? "Placing order..." : "Confirm & place order atomically"}
              </button>
              <button
                type="button"
                disabled={busy || !approved || (preview.requires_high_value_ack && !highValueApproved)}
                onClick={() => handlePlaceOrder(true)}
                className="btn-primary py-3 text-sm disabled:opacity-40"
              >
                Confirm &amp; open sandbox payment
              </button>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
