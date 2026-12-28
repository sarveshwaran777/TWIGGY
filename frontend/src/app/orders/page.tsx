"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Clock, MapPin, ReceiptText, ShoppingBag } from "lucide-react";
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
      <div className="flex flex-col gap-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="eyebrow">Orders</div>
            <h1 className="page-title mt-2 flex items-center gap-2.5">
              <ShoppingBag className="h-6 w-6 text-brand-500" />
              Your Orders
            </h1>
            <p className="page-subtitle">
              Track live preparation and delivery status for every order.
            </p>
          </div>
          {token && !loading && orders.length > 0 && (
            <div className="chip bg-white dark:bg-stone-900">
              <ReceiptText className="h-3.5 w-3.5 text-brand-500" /> {orders.length}{" "}
              {orders.length === 1 ? "order" : "orders"}
            </div>
          )}
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState
            title="Sign in to view your orders"
            description="Orders are strictly isolated per authenticated user."
            action={
              <Link href="/auth" className="btn-primary">
                Sign in
              </Link>
            }
          />
        ) : loading ? (
          <div className="flex flex-col gap-3">
            {[1, 2, 3].map((n) => (
              <div key={n} className="card-surface rounded-2xl p-5">
                <div className="skeleton mb-3 h-4 w-1/3 rounded-md" />
                <div className="skeleton h-3 w-1/2 rounded-md" />
              </div>
            ))}
          </div>
        ) : orders.length === 0 ? (
          <EmptyState
            title="No orders placed yet"
            description="Start a conversation with Twiggy or browse restaurants to place your first verified order."
            action={
              <Link href="/twiggy" className="btn-primary">
                Open Twiggy
              </Link>
            }
          />
        ) : (
          <div className="flex flex-col gap-3">
            {orders.map((o) => (
              <Link
                key={o.id}
                href={`/orders/${o.id}`}
                className="card-surface hover-lift group flex flex-col justify-between gap-4 rounded-2xl p-5 sm:flex-row sm:items-center"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-display text-lg font-semibold tracking-tight">{o.restaurant_name}</span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                        o.status === "DELIVERED"
                          ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                          : o.status === "FAILED" || o.status === "CANCELLED"
                          ? "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                          : "bg-brand-100 text-brand-800 dark:bg-brand-950/60 dark:text-brand-300"
                      }`}
                    >
                      {o.status}
                    </span>
                  </div>
                  <div className="mt-1.5 text-xs text-stone-600 dark:text-stone-300">
                    {o.items.map((it) => `${it.quantity}× ${it.dish_name}`).join(" · ")}
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-stone-400">
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3" /> {o.delivery_city}
                    </span>
                    <span className="font-mono">#{o.id.slice(0, 8)}</span>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-4">
                  <div className="text-right">
                    <div className="text-base font-bold tabular-nums">₹{o.total_amount}</div>
                    <div className="mt-0.5 inline-flex items-center gap-1 text-[11px] text-stone-500 dark:text-stone-400">
                      <Clock className="h-3 w-3" /> ETA {o.eta_minutes}m
                    </div>
                  </div>
                  <span className="flex h-8 w-8 items-center justify-center rounded-full border border-stone-200 text-stone-400 transition group-hover:border-brand-400 group-hover:text-brand-600 dark:border-stone-700">
                    <ArrowUpRight className="h-4 w-4" />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
