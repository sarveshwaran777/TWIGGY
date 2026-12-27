"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Compass, Percent, Plus, Sparkles } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface OptimizerSolution {
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  restaurant_rating: number;
  items: Array<{ dish_id: string; name: string; price: number }>;
  subtotal: number;
  delivery_fee: number;
  recommended_promo: string | null;
  discount_amount: number;
  net_total: number;
  budget_remaining: number;
  eta_minutes: number;
  economic_rationale: string;
}

interface MultiPlan {
  orchestration_session_id: string;
  combined_total: number;
  max_eta_minutes: number;
  within_budget: boolean;
  single_restaurant_contract_note: string;
  merchant_baskets: Array<{
    restaurant_id: string;
    restaurant_name: string;
    cuisine: string;
    basket_total: number;
    eta_minutes: number;
    items: Array<{ dish_id: string; name: string; price: number }>;
  }>;
}

export default function OptimizerPage() {
  const { token, profile, refreshCart, notify } = useAuth();
  const [budget, setBudget] = useState(profile?.default_budget || 350);
  const [cuisine, setCuisine] = useState("");
  const [solutions, setSolutions] = useState<OptimizerSolution[]>([]);
  const [multiPlan, setMultiPlan] = useState<MultiPlan | null>(null);
  const [multiGoal, setMultiGoal] = useState("South Indian main + Dessert");
  const [multiBudget, setMultiBudget] = useState(600);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function solveBudget(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch<{ solutions: OptimizerSolution[] }>("/api/optimizer/solve", {
        method: "POST",
        body: { budget, cuisine: cuisine || undefined },
      });
      setSolutions(res.solutions);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Optimization failed");
    } finally {
      setBusy(false);
    }
  }

  async function planMultiRestaurant(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch<MultiPlan>("/api/multi-restaurant/plan", {
        method: "POST",
        body: { meal_goal: multiGoal, total_budget: multiBudget, cuisines: ["South Indian", "Desserts"] },
      });
      setMultiPlan(res);
      notify("Multi-restaurant orchestration plan created.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Multi-restaurant planning failed");
    } finally {
      setBusy(false);
    }
  }

  async function loadToCart(dishIds: string[], orchestrationId?: string) {
    try {
      for (let i = 0; i < dishIds.length; i++) {
        await apiFetch("/api/cart/items", {
          method: "POST",
          body: {
            dish_id: dishIds[i],
            quantity: 1,
            orchestration_session_id: orchestrationId,
            replace_existing_restaurant_cart: i === 0,
          },
        });
      }
      await refreshCart();
      notify("Loaded items into your active cart.", "success");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not load cart", "error");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Percent className="w-6 h-6 text-brand-500" />
            Genie Price Optimizer & Multi-Restaurant Planner
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Innovations 04 & 05: Multi-objective cost/fee/promo optimization and cross-merchant meal planning preserving single-restaurant checkout.
          </p>
        </div>

        <ErrorBanner message={error} />

        {/* Innovation 04 */}
        <form onSubmit={solveBudget} className="card-surface rounded-2xl p-5 flex flex-col gap-4">
          <div className="font-bold text-sm flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-brand-500" />
            Innovation 04: Multi-Objective Budget Solver
          </div>
          <div className="grid sm:grid-cols-3 gap-3 text-xs">
            <label className="flex flex-col gap-1 font-medium">
              Maximum Total Budget (₹)
              <input
                type="number"
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
            </label>
            <label className="flex flex-col gap-1 font-medium">
              Cuisine (Optional)
              <input
                value={cuisine}
                onChange={(e) => setCuisine(e.target.value)}
                placeholder="e.g. South Indian, North Indian"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
            </label>
            <div className="flex items-end">
              <button
                type="submit"
                disabled={!token || busy}
                className="w-full px-4 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white font-semibold"
              >
                Optimize Meals
              </button>
            </div>
          </div>
        </form>

        {solutions.length > 0 && (
          <div className="grid sm:grid-cols-2 gap-4">
            {solutions.map((s, idx) => (
              <div key={idx} className="card-surface rounded-2xl p-4 flex flex-col justify-between gap-3 text-xs">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-sm">{s.restaurant_name}</span>
                    {s.recommended_promo && (
                      <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 font-bold text-[10px]">
                        PROMO: {s.recommended_promo}
                      </span>
                    )}
                  </div>
                  <div className="text-stone-500 mt-0.5">
                    {s.cuisine} · {s.restaurant_rating}★ · ETA {s.eta_minutes} min
                  </div>
                  <div className="mt-2 font-medium">
                    {s.items.map((it) => `${it.name} (₹${it.price})`).join(" + ")}
                  </div>
                  <p className="text-[11px] text-stone-500 mt-2">{s.economic_rationale}</p>
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-stone-100 dark:border-stone-800">
                  <div>
                    <span className="font-bold text-base">₹{s.net_total}</span>
                    <span className="text-[11px] text-emerald-600 ml-2">Saved ₹{s.discount_amount}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => loadToCart(s.items.map((i) => i.dish_id))}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-500 text-white font-semibold"
                  >
                    <Plus className="w-3 h-3" /> Load Bundle
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Innovation 05 */}
        <form onSubmit={planMultiRestaurant} className="card-surface rounded-2xl p-5 flex flex-col gap-4">
          <div className="font-bold text-sm flex items-center gap-2">
            <Compass className="w-4 h-4 text-brand-500" />
            Innovation 05: Multi-Restaurant Basket Intelligence
          </div>
          <div className="grid sm:grid-cols-3 gap-3 text-xs">
            <input
              value={multiGoal}
              onChange={(e) => setMultiGoal(e.target.value)}
              placeholder="Meal Goal"
              className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
            />
            <input
              type="number"
              value={multiBudget}
              onChange={(e) => setMultiBudget(Number(e.target.value))}
              placeholder="Combined Budget (₹)"
              className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
            />
            <button
              type="submit"
              disabled={!token || busy}
              className="px-4 py-2 rounded-xl subtle-surface font-semibold hover:border-brand-400"
            >
              Plan Multi-Restaurant Meal
            </button>
          </div>
        </form>

        {multiPlan && (
          <div className="card-surface rounded-2xl p-5 flex flex-col gap-4 text-xs">
            <div className="flex flex-wrap justify-between gap-2">
              <div>
                <div className="font-mono text-[11px] text-stone-400">Session: {multiPlan.orchestration_session_id}</div>
                <div className="font-bold text-base">
                  Combined Total: ₹{multiPlan.combined_total} · Max ETA: {multiPlan.max_eta_minutes} min
                </div>
              </div>
              <Link href="/orders/preview" className="px-3 py-2 rounded-xl bg-brand-500 text-white font-semibold">
                Go to Checkout Preview
              </Link>
            </div>
            <div className="text-[11px] text-stone-500">{multiPlan.single_restaurant_contract_note}</div>
            <div className="grid sm:grid-cols-2 gap-3">
              {multiPlan.merchant_baskets.map((b) => (
                <div key={b.restaurant_id} className="subtle-surface rounded-xl p-4 flex flex-col justify-between gap-2">
                  <div>
                    <div className="font-bold text-sm">{b.restaurant_name}</div>
                    <div className="text-stone-500">{b.cuisine} · ETA {b.eta_minutes} min</div>
                    <div className="mt-2">{b.items.map((it) => `${it.name} (₹${it.price})`).join(", ")}</div>
                  </div>
                  <div className="flex justify-between items-center pt-2">
                    <span className="font-bold">Basket: ₹{b.basket_total}</span>
                    <button
                      type="button"
                      onClick={() => loadToCart(b.items.map((i) => i.dish_id), multiPlan.orchestration_session_id)}
                      className="px-2.5 py-1.5 rounded-lg bg-brand-500 text-white font-semibold"
                    >
                      Stage Basket
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
