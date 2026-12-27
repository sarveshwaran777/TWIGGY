"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Clock, Minus, Plus, ShieldCheck, ShoppingBag, Trash2 } from "lucide-react";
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
      <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
        <div className="flex items-center gap-2 font-semibold text-sm">
          <ShoppingBag className="w-4 h-4 text-brand-500" />
          Live Cart
        </div>
        <p className="text-xs text-stone-500 dark:text-stone-400">
          Sign in or generate an evaluation token to synchronize your protected cart across Genie and external MCP clients.
        </p>
        <Link
          href="/auth"
          className="text-center px-3 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold transition"
        >
          Sign In / Eval Token
        </Link>
      </div>
    );
  }

  return (
    <div className="card-surface rounded-2xl p-5 flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 font-semibold text-sm">
          <ShoppingBag className="w-4 h-4 text-brand-500" />
          Live Cart
        </div>
        <SafetyBadge status={cart?.safety_status || "PASS"} />
      </div>

      {!cart || cart.items.length === 0 ? (
        <div className="py-6 text-center text-xs text-stone-500 dark:text-stone-400">
          Your cart is empty. Ask Genie for safe recommendations or add dishes from the menu explorer.
        </div>
      ) : (
        <>
          <div className="subtle-surface rounded-xl px-3 py-2 text-xs flex items-center justify-between">
            <div>
              <div className="font-semibold">{cart.restaurant_name}</div>
              <div className="text-stone-500 dark:text-stone-400">{cart.city}</div>
            </div>
            <div className="flex items-center gap-1 text-stone-600 dark:text-stone-300 font-medium">
              <Clock className="w-3.5 h-3.5 text-brand-500" />
              {cart.eta_minutes} min
            </div>
          </div>

          <div className="flex flex-col gap-2.5 max-h-64 overflow-y-auto pr-1">
            {cart.items.map((item) => (
              <div
                key={item.id}
                className="border border-stone-200 dark:border-stone-800 rounded-xl p-2.5 text-xs flex flex-col gap-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold leading-tight">{item.dish_name}</div>
                    <div className="text-stone-500 dark:text-stone-400 mt-0.5">
                      ₹{item.unit_price} each · Safety: {item.safety_status}
                    </div>
                  </div>
                  <span className="font-semibold">₹{item.line_total}</span>
                </div>
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => updateQty(item.id, item.quantity - 1)}
                      aria-label={`Decrease quantity of ${item.dish_name}`}
                      className="w-6 h-6 rounded-lg border border-stone-300 dark:border-stone-700 flex items-center justify-center hover:bg-stone-100 dark:hover:bg-stone-800"
                    >
                      <Minus className="w-3 h-3" />
                    </button>
                    <span className="w-6 text-center font-semibold">{item.quantity}</span>
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => updateQty(item.id, item.quantity + 1)}
                      aria-label={`Increase quantity of ${item.dish_name}`}
                      className="w-6 h-6 rounded-lg border border-stone-300 dark:border-stone-700 flex items-center justify-center hover:bg-stone-100 dark:hover:bg-stone-800"
                    >
                      <Plus className="w-3 h-3" />
                    </button>
                  </div>
                  <button
                    type="button"
                    disabled={busyId === item.id}
                    onClick={() => removeItem(item.id)}
                    aria-label={`Remove ${item.dish_name}`}
                    className="text-stone-400 hover:text-red-500 transition"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="border-t border-stone-200 dark:border-stone-800 pt-3 flex flex-col gap-1.5 text-xs">
            <div className="flex justify-between text-stone-500 dark:text-stone-400">
              <span>Subtotal</span>
              <span>₹{cart.subtotal}</span>
            </div>
            {typeof cart.tax_amount === "number" && (
              <div className="flex justify-between text-stone-500 dark:text-stone-400">
                <span>Estimated GST (5%)</span>
                <span>₹{cart.tax_amount}</span>
              </div>
            )}
            <div className="flex justify-between text-stone-500 dark:text-stone-400">
              <span>Delivery Fee</span>
              <span>{cart.delivery_fee === 0 ? "FREE" : `₹${cart.delivery_fee}`}</span>
            </div>
            <div className="flex justify-between font-bold text-sm pt-1">
              <span>Total</span>
              <span>₹{cart.total_amount}</span>
            </div>
          </div>

          <div className="text-[11px] text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 rounded-lg px-2.5 py-2 flex items-start gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>
              Cross-contamination: {cart.cross_contamination_status}.
              {cart.requires_high_value_ack ? " Extra confirmation required (>₹2,000)." : " Preview required before placing."}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <Link
              href="/cart"
              className="text-center px-3 py-2 rounded-xl border border-stone-300 dark:border-stone-700 text-xs font-semibold hover:bg-stone-100 dark:hover:bg-stone-800 transition"
            >
              Open Cart
            </Link>
            <Link
              href="/orders/preview"
              className="text-center px-3 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold transition"
            >
              Preview Order
            </Link>
          </div>
        </>
      )}
    </div>
  );
}
