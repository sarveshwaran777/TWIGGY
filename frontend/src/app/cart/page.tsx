"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, Minus, Plus, ShieldCheck, ShoppingBag, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DietBadge, EmptyState, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export default function CartPage() {
  const { token, cart, refreshCart, notify } = useAuth();

  async function updateQty(id: string, quantity: number) {
    try {
      await apiFetch(`/api/cart/items/${id}`, { method: "PATCH", body: { quantity } });
      await refreshCart();
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to update cart", "error");
    }
  }

  async function removeItem(id: string) {
    try {
      await apiFetch(`/api/cart/items/${id}`, { method: "DELETE" });
      await refreshCart();
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to remove item", "error");
    }
  }

  return (
    <AppShell showRightCart={false}>
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="eyebrow">Basket</div>
            <h1 className="page-title mt-2 flex items-center gap-2.5">
              <ShoppingBag className="h-6 w-6 text-brand-500" />
              Your Cart
            </h1>
            <p className="page-subtitle">
              Review your dishes, delivery fee, and safety check before checkout.
            </p>
          </div>
          {cart && cart.items.length > 0 && <SafetyBadge status={cart.safety_status} />}
        </div>

        {!token ? (
          <EmptyState
            title="Sign in to view your cart"
            description="Your active cart is strictly scoped to your authenticated user profile."
            action={
              <Link href="/auth" className="btn-primary">
                Sign in
              </Link>
            }
          />
        ) : !cart || cart.items.length === 0 ? (
          <EmptyState
            title="Your cart is empty"
            description="Explore safe restaurants or ask Twiggy to find dishes matching your dietary profile."
            action={
              <div className="flex gap-2">
                <Link href="/twiggy" className="btn-primary">
                  Ask Twiggy
                </Link>
                <Link href="/restaurants" className="btn-secondary">
                  Explore restaurants
                </Link>
              </div>
            }
          />
        ) : (
          <div className="grid items-start gap-5 lg:grid-cols-[1.45fr_0.85fr]">
            <div className="card-surface flex flex-col gap-4 rounded-3xl p-6">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-4 dark:border-stone-800">
                <div>
                  <div className="font-display text-xl font-semibold tracking-tight">{cart.restaurant_name}</div>
                  <div className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">
                    {cart.city} · ETA {cart.eta_minutes} min
                  </div>
                </div>
                <Link
                  href={`/restaurants/${cart.restaurant_id}`}
                  className="text-xs font-semibold text-brand-600 hover:underline dark:text-brand-400"
                >
                  View restaurant menu
                </Link>
              </div>

              <div className="flex flex-col gap-3">
                {cart.items.map((item) => (
                  <div
                    key={item.id}
                    className="subtle-surface flex flex-col gap-3 rounded-2xl p-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-bold">{item.dish_name}</span>
                        <SafetyBadge status={item.safety_status} />
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-stone-600 dark:text-stone-300">
                        <DietBadge vegType={item.veg_type} jain={item.jain_friendly} />
                        <span>₹{item.unit_price} each</span>
                      </div>
                      <div className="mt-1 text-[11px] text-stone-500 dark:text-stone-400">{item.safety_reason}</div>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <div className="flex items-center gap-1 rounded-xl border border-stone-200 bg-white p-1 dark:border-stone-700 dark:bg-stone-900">
                        <button
                          type="button"
                          aria-label={`Decrease ${item.dish_name}`}
                          onClick={() => updateQty(item.id, item.quantity - 1)}
                          className="flex h-6 w-6 items-center justify-center rounded-lg transition hover:bg-stone-100 dark:hover:bg-stone-800"
                        >
                          <Minus className="h-3.5 w-3.5" />
                        </button>
                        <span className="w-6 text-center text-sm font-bold">{item.quantity}</span>
                        <button
                          type="button"
                          aria-label={`Increase ${item.dish_name}`}
                          onClick={() => updateQty(item.id, item.quantity + 1)}
                          className="flex h-6 w-6 items-center justify-center rounded-lg transition hover:bg-stone-100 dark:hover:bg-stone-800"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <span className="w-16 text-right text-sm font-bold tabular-nums">₹{item.line_total}</span>
                      <button
                        type="button"
                        aria-label={`Remove ${item.dish_name}`}
                        onClick={() => removeItem(item.id)}
                        className="rounded-lg p-1.5 text-stone-400 transition hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/40"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="card-surface flex flex-col gap-4 rounded-3xl p-6 lg:sticky lg:top-8">
              <div className="text-sm font-bold">Order summary</div>
              <div className="flex flex-col gap-2 text-sm">
                <div className="flex justify-between text-stone-500 dark:text-stone-400">
                  <span>Subtotal</span>
                  <span className="tabular-nums">₹{cart.subtotal}</span>
                </div>
                {typeof cart.tax_amount === "number" && (
                  <div className="flex justify-between text-stone-500 dark:text-stone-400">
                    <span>Estimated GST (5%)</span>
                    <span className="tabular-nums">₹{cart.tax_amount}</span>
                  </div>
                )}
                <div className="flex justify-between text-stone-500 dark:text-stone-400">
                  <span>Delivery fee</span>
                  <span className="tabular-nums">{cart.delivery_fee === 0 ? "FREE" : `₹${cart.delivery_fee}`}</span>
                </div>
                <div className="mt-1 flex justify-between border-t border-dashed border-stone-200 pt-3 text-base font-bold dark:border-stone-800">
                  <span>Total</span>
                  <span className="tabular-nums">₹{cart.total_amount}</span>
                </div>
              </div>

              <div className="flex items-start gap-2 rounded-xl border border-amber-200/80 bg-amber-50/80 px-3 py-2.5 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  Cross-contamination: {cart.cross_contamination_status ?? "UNKNOWN"}. Preview and explicit confirmation
                  are required before placing an order.
                </span>
              </div>

              <Link href="/orders/preview" className="btn-primary w-full py-3 text-sm">
                Proceed to order preview <ArrowRight className="h-4 w-4" />
              </Link>
              <Link href="/substitutions" className="btn-secondary w-full">
                Find substitutions
              </Link>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
