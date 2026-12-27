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
      <div className="max-w-3xl mx-auto flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Lock className="w-6 h-6 text-brand-500" />
            Two-Stage Order Preview & Confirmation
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Stage 1 binds an HMAC-SHA256 confirmation ID to your exact cart hash. Any cart modification invalidates the preview.
          </p>
        </div>

        <ErrorBanner message={error} />

        <form onSubmit={generatePreview} className="card-surface rounded-2xl p-5 flex flex-col gap-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <label className="text-xs font-medium flex flex-col gap-1">
              Delivery Address
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder={profile?.address_line || "Use profile address"}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
              />
            </label>
            <label className="text-xs font-medium flex flex-col gap-1">
              Promo Code (Optional: GENIE15, FREEDEL, FLAT50)
              <input
                type="text"
                value={promoCode}
                onChange={(e) => setPromoCode(e.target.value)}
                placeholder="e.g. GENIE15"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
              />
            </label>
          </div>
          {cart?.safety_status === "UNKNOWN" && (
            <label className="flex items-center gap-2 text-xs text-amber-700 dark:text-amber-300 font-medium">
              <input type="checkbox" checked={ackUnknown} onChange={(e) => setAckUnknown(e.target.checked)} />
              Acknowledge missing declared allergen evidence (UNKNOWN safety state).
            </label>
          )}
          <button
            type="submit"
            disabled={busy || !cart || cart.items.length === 0}
            className="self-start px-5 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white text-xs font-semibold"
          >
            {busy ? "Generating Preview..." : "Generate Stage-1 Preview & Confirmation ID"}
          </button>
        </form>

        {preview && (
          <div className="card-surface rounded-2xl p-6 border-2 border-brand-400 flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-mono text-stone-400">Confirmation: {preview.confirmation_id}</div>
                <h2 className="font-bold text-lg">{preview.restaurant_name}</h2>
              </div>
              <SafetyBadge status={preview.safety_status} />
            </div>

            <div className="subtle-surface rounded-xl p-3 text-xs grid sm:grid-cols-2 gap-2">
              <div>Delivery City: <strong>{preview.delivery_city}</strong></div>
              <div>Estimated ETA: <strong>{preview.eta_minutes} minutes</strong></div>
              <div className="sm:col-span-2">Address: <strong>{preview.delivery_address}</strong></div>
              <div className="sm:col-span-2 font-mono text-[10px] text-stone-500 truncate">
                Cart Hash: {preview.cart_hash}
              </div>
            </div>

            <div className="flex flex-col gap-1 text-sm border-t border-stone-200 dark:border-stone-800 pt-3">
              <div className="flex justify-between"><span>Subtotal</span><span>₹{preview.subtotal}</span></div>
              <div className="flex justify-between"><span>GST / Taxes (5%)</span><span>₹{preview.tax_amount ?? 0}</span></div>
              <div className="flex justify-between"><span>Delivery Fee</span><span>₹{preview.delivery_fee}</span></div>
              <div className="flex justify-between text-emerald-600"><span>Promo Discount</span><span>-₹{preview.discount_amount}</span></div>
              <div className="flex justify-between font-bold text-base pt-1"><span>Total Payable</span><span>₹{preview.total_amount}</span></div>
            </div>

            <div className="rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 p-3 text-xs text-amber-800 dark:text-amber-200 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{preview.disclaimer}</span>
            </div>

            <label className="flex items-center gap-2 text-xs font-semibold">
              <input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} />
              I explicitly approve placing this order with {preview.restaurant_name} for ₹{preview.total_amount}.
            </label>

            {preview.requires_high_value_ack && (
              <label className="flex items-center gap-2 text-xs font-semibold text-rose-600 dark:text-rose-400">
                <input type="checkbox" checked={highValueApproved} onChange={(e) => setHighValueApproved(e.target.checked)} />
                HIGH-VALUE SAFETY GATE: I additionally confirm this order exceeds ₹2,000.
              </label>
            )}

            <div className="grid sm:grid-cols-2 gap-3">
              <button
                type="button"
                disabled={busy || !approved || (preview.requires_high_value_ack && !highValueApproved)}
                onClick={() => handlePlaceOrder(false)}
                className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white text-sm font-semibold"
              >
                <CheckCircle2 className="w-4 h-4" />
                {busy ? "Placing Order..." : "Confirm & Place Order Atomically"}
              </button>
              <button
                type="button"
                disabled={busy || !approved || (preview.requires_high_value_ack && !highValueApproved)}
                onClick={() => handlePlaceOrder(true)}
                className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-40 text-white text-sm font-semibold"
              >
                Confirm & Open Sandbox Payment
              </button>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
