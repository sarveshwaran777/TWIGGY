"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, ShoppingBag } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface OrderSummary {
  id: string;
  restaurant_name: string;
  status: string;
  total_amount: number;
  eta_minutes: number;
  delivery_city: string;
  placed_at: string;
  items: Array<{ dish_name: string; quantity: number }>;
}

export default function OrdersHistoryPage() {
  const { token } = useAuth();
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }
    apiFetch<OrderSummary[]>("/api/orders")
      .then(setOrders)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load orders"))
      .finally(() => setLoading(false));
  }, [token]);

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <ShoppingBag className="w-6 h-6 text-brand-500" />
            Order History
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Immutable order snapshots, live delivery tracking, and autonomous failure recovery.
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState
            title="Sign in to view your orders"
            description="Orders are strictly isolated per authenticated user."
            action={
              <Link href="/auth" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                Sign In
              </Link>
            }
          />
        ) : loading ? (
          <div className="card-surface rounded-2xl p-8 animate-pulse h-40" />
        ) : orders.length === 0 ? (
          <EmptyState
            title="No orders placed yet"
            description="Start a conversation with Genie or browse restaurants to place your first verified order."
            action={
              <Link href="/genie" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                Open Genie
              </Link>
            }
          />
        ) : (
          <div className="flex flex-col gap-3">
            {orders.map((o) => (
              <Link
                key={o.id}
                href={`/orders/${o.id}`}
                className="card-surface rounded-2xl p-5 hover:border-brand-400 transition flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm">{o.restaurant_name}</span>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold ${
                        o.status === "DELIVERED"
                          ? "bg-emerald-100 text-emerald-800"
                          : o.status === "FAILED" || o.status === "CANCELLED"
                          ? "bg-red-100 text-red-800"
                          : "bg-brand-100 text-brand-800"
                      }`}
                    >
                      {o.status}
                    </span>
                  </div>
                  <div className="text-xs text-stone-500 mt-1">
                    {o.items.map((it) => `${it.quantity}x ${it.dish_name}`).join(", ")}
                  </div>
                  <div className="text-[11px] text-stone-400 mt-1 font-mono">
                    ID: {o.id} · {o.delivery_city}
                  </div>
                </div>
                <div className="flex items-center gap-4">
                  <div className="text-right">
                    <div className="font-bold text-sm">₹{o.total_amount}</div>
                    <div className="text-[11px] text-stone-500">ETA {o.eta_minutes}m</div>
                  </div>
                  <ArrowRight className="w-4 h-4 text-brand-500" />
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
