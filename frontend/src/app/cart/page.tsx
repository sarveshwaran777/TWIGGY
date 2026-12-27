"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";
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
      <div className="max-w-3xl mx-auto flex flex-col gap-5">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
              <ShoppingBag className="w-6 h-6 text-brand-500" />
              Live Cart
            </h1>
            <p className="text-xs text-stone-500 mt-1">
              Single-restaurant protected basket synchronized with MCP and Genie.
            </p>
          </div>
          {cart && cart.items.length > 0 && <SafetyBadge status={cart.safety_status} />}
        </div>

        {!token ? (
          <EmptyState
            title="Sign in to view your cart"
            description="Your active cart is strictly scoped to your authenticated user profile."
            action={
              <Link href="/auth" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                Sign In
              </Link>
            }
          />
        ) : !cart || cart.items.length === 0 ? (
          <EmptyState
            title="Your cart is empty"
            description="Explore safe restaurants or ask Genie to find dishes matching your dietary profile."
            action={
              <div className="flex gap-2">
                <Link href="/genie" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                  Ask Genie
                </Link>
                <Link href="/restaurants" className="px-4 py-2 rounded-xl subtle-surface text-xs font-semibold">
                  Explore Restaurants
                </Link>
              </div>
            }
          />
        ) : (
          <div className="card-surface rounded-2xl p-6 flex flex-col gap-4">
            <div className="flex items-center justify-between border-b border-stone-200 dark:border-stone-800 pb-3">
              <div>
                <div className="font-bold text-base">{cart.restaurant_name}</div>
                <div className="text-xs text-stone-500">{cart.city} · ETA {cart.eta_minutes} min</div>
              </div>
              <Link href={`/restaurants/${cart.restaurant_id}`} className="text-xs text-brand-600 font-semibold hover:underline">
                View Restaurant Menu
              </Link>
            </div>

            <div className="flex flex-col gap-3">
              {cart.items.map((item) => (
                <div key={item.id} className="subtle-surface rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-sm">{item.dish_name}</span>
                      <SafetyBadge status={item.safety_status} />
                    </div>
                    <div className="mt-1 flex items-center gap-3 text-xs">
                      <DietBadge vegType={item.veg_type} jain={item.jain_friendly} />
                      <span>₹{item.unit_price} each</span>
                    </div>
                    <div className="text-[11px] text-stone-500 mt-1">{item.safety_reason}</div>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => updateQty(item.id, item.quantity - 1)}
                        className="w-7 h-7 rounded-lg border border-stone-300 dark:border-stone-700 flex items-center justify-center"
                      >
                        <Minus className="w-3.5 h-3.5" />
                      </button>
                      <span className="w-7 text-center font-bold text-sm">{item.quantity}</span>
                      <button
                        type="button"
                        onClick={() => updateQty(item.id, item.quantity + 1)}
                        className="w-7 h-7 rounded-lg border border-stone-300 dark:border-stone-700 flex items-center justify-center"
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    <span className="font-bold text-sm w-16 text-right">₹{item.line_total}</span>
                    <button
                      type="button"
                      onClick={() => removeItem(item.id)}
                      className="text-stone-400 hover:text-red-500"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="border-t border-stone-200 dark:border-stone-800 pt-4 flex flex-col gap-1.5 text-sm">
              <div className="flex justify-between text-stone-500">
                <span>Subtotal</span>
                <span>₹{cart.subtotal}</span>
              </div>
              <div className="flex justify-between text-stone-500">
                <span>Delivery Fee</span>
                <span>{cart.delivery_fee === 0 ? "FREE" : `₹${cart.delivery_fee}`}</span>
              </div>
              <div className="flex justify-between font-bold text-base pt-1">
                <span>Total</span>
                <span>₹{cart.total_amount}</span>
              </div>
            </div>

            <div className="flex justify-end gap-3 pt-2">
              <Link href="/substitutions" className="px-4 py-2.5 rounded-xl subtle-surface text-xs font-semibold">
                Find Substitutions
              </Link>
              <Link
                href="/orders/preview"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold"
              >
                Proceed to Order Preview <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
