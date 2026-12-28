"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowRight, Clock, MapPin, Minus, Plus, ShieldCheck, ShoppingBag, Trash2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { SafetyBadge } from "@/components/ui";

export function CartPanel() {
  const { token, cart, refreshCart, notify } = useAuth();
  const [busyId, setBusyId] = useState<string | null>(null);

  async function updateQty(itemId: string, quantity: number) {
    setBusyId(itemId);
    try {
      await apiFetch(`/api/cart/items/${itemId}`, { method: "PATCH", body: { quantity } });
      await refreshCart();
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to update item", "error");
    } finally {
      setBusyId(null);
    }
  }

  async function removeItem(itemId: string) {
    setBusyId(itemId);
    try {
      await apiFetch(`/api/cart/items/${itemId}`, { method: "DELETE" });
      await refreshCart();
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to remove item", "error");
    } finally {
      setBusyId(null);
    }
  }

  if (!token) {
    return (
      <div className="card-surface rounded-2xl p-5">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-950/60 dark:text-brand-300">
            <ShoppingBag className="h-4 w-4" />
          </span>
          Live Cart
        </div>
        <p className="mt-3 text-xs leading-relaxed text-stone-500 dark:text-stone-400">
          Sign in or generate an evaluation token to sync your protected basket across Twiggy, Genie, and external MCP
          clients.
        </p>
        <Link href="/auth" className="btn-primary mt-4 w-full">
          Sign in / Eval token
        </Link>
      </div>
    );
  }

  const itemCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  return (
    <div className="card-surface flex flex-col gap-4 rounded-2xl p-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-950/60 dark:text-brand-300">
            <ShoppingBag className="h-4 w-4" />
          </span>
          Live Cart
          {itemCount > 0 && (
            <span className="rounded-full bg-stone-900 px-1.5 py-0.5 text-[10px] font-bold text-white dark:bg-white dark:text-stone-900">
              {itemCount}
            </span>
          )}
        </div>
        <SafetyBadge status={cart?.safety_status || "PASS"} />
      </div>

      {!cart || cart.items.length === 0 ? (
        <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-stone-200 px-4 py-8 text-center dark:border-stone-800">
          <ShoppingBag className="h-6 w-6 text-stone-300 dark:text-stone-600" />
          <p className="text-xs leading-relaxed text-stone-500 dark:text-stone-400">
            Your cart is empty. Ask Twiggy for safe recommendations or add dishes from the menu explorer.
          </p>
          <Link href="/twiggy" className="btn-secondary mt-1 text-xs">
            Ask Twiggy
          </Link>
        </div>
      ) : (
        <>
          <div className="subtle-surface flex items-center justify-between gap-2 rounded-xl px-3 py-2.5">
            <div className="min-w-0">
              <div className="truncate text-xs font-semibold">{cart.restaurant_name}</div>
              <div className="mt-0.5 flex items-center gap-1 text-[11px] text-stone-500 dark:text-stone-400">
                <MapPin className="h-3 w-3" /> {cart.city}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-1 rounded-lg bg-white px-2 py-1 text-[11px] font-semibold text-stone-700 shadow-sm dark:bg-stone-900 dark:text-stone-200">
              <Clock className="h-3 w-3 text-brand-500" />
              {cart.eta_minutes} min
            </div>
          </div>

          <div className="flex max-h-72 flex-col gap-2 overflow-y-auto pr-1">
            {cart.items.map((item) => (
              <div
                key={item.id}
                className="group rounded-xl border border-stone-200/80 bg-white/60 p-2.5 text-xs transition hover:border-stone-300 dark:border-stone-800 dark:bg-stone-900/40"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate font-semibold leading-tight">{item.dish_name}</div>
                    <div className="mt-0.5 text-[11px] text-stone-500 dark:text-stone-400">
                      ₹{item.unit_price} each · Safety: {item.safety_status}
                    </div>
                  </div>
                  <span className="font-semibold tabular-nums">₹{item.line_total}</span>
                </div>
                <div className="mt-2 flex items-center justify-between">
                  <div className="flex items-center gap-1 rounded-lg border border-stone-200 bg-white p-0.5 dark:border-stone-700 dark:bg-stone-900">
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => updateQty(item.id, item.quantity - 1)}
                      aria-label={`Decrease quantity of ${item.dish_name}`}
                      className="flex h-5 w-5 items-center justify-center rounded-md transition hover:bg-stone-100 dark:hover:bg-stone-800"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="w-5 text-center font-semibold">{item.quantity}</span>
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => updateQty(item.id, item.quantity + 1)}
                      aria-label={`Increase quantity of ${item.dish_name}`}
                      className="flex h-5 w-5 items-center justify-center rounded-md transition hover:bg-stone-100 dark:hover:bg-stone-800"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                  </div>
                  <button
                    type="button"
                    disabled={busyId === item.id}
                    onClick={() => removeItem(item.id)}
                    aria-label={`Remove ${item.dish_name}`}
                    className="rounded-md p-1 text-stone-400 transition hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-col gap-1.5 border-t border-stone-200/80 pt-3 text-xs dark:border-stone-800">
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
            <div className="mt-1 flex justify-between border-t border-dashed border-stone-200 pt-2 text-sm font-bold dark:border-stone-800">
              <span>Total</span>
              <span className="tabular-nums">₹{cart.total_amount}</span>
            </div>
          </div>

          <div className="flex items-start gap-2 rounded-xl border border-amber-200/80 bg-amber-50/80 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              Cross-contamination: {cart.cross_contamination_status}.
              {cart.requires_high_value_ack
                ? " Extra confirmation required (>₹2,000)."
                : " Preview required before placing."}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <Link href="/cart" className="btn-secondary text-xs">
              Open cart
            </Link>
            <Link href="/orders/preview" className="btn-primary text-xs">
              Preview <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </>
      )}
    </div>
  );
}
