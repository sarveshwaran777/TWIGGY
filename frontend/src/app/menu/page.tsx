"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Plus, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DietBadge, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface RecommendationItem {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  price: number;
  estimated_total: number;
  eta_minutes: number;
  safety_status: string;
  reason: string;
}

export default function MenuExplorerPage() {
  const { token, profile, refreshCart, notify } = useAuth();
  const [query, setQuery] = useState("vegetarian food under 400");
  const [maxPrice, setMaxPrice] = useState<string>("400");
  const [city, setCity] = useState(profile?.city || "Bengaluru");
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function searchDishes() {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ recommendations: RecommendationItem[] }>("/api/intelligence/recommend", {
        method: "POST",
        body: {
          query,
          city,
          max_budget: maxPrice ? Number(maxPrice) : null,
          limit: 20,
          allow_unknown_fallback: true,
        },
      });
      setItems(res.recommendations);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to explore menu");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (profile?.city) setCity(profile.city);
    if (token) searchDishes();
  }, [token]);

  async function addDish(d: RecommendationItem) {
    try {
      await apiFetch("/api/cart/items", {
        method: "POST",
        body: { dish_id: d.dish_id, quantity: 1, acknowledge_unknown_allergen: d.safety_status === "UNKNOWN" },
      });
      await refreshCart();
      notify(`Added ${d.dish_name} to cart.`, "success");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to add dish", "error");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Smart Menu Explorer</h1>
          <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
            Cross-restaurant semantic dish search across 3,000 dishes filtered deterministically by your safety profile.
          </p>
        </div>

        {!token && (
          <div className="card-surface rounded-2xl p-6 flex items-center justify-between">
            <span className="text-sm">Sign in to evaluate cross-restaurant dishes against your diet & allergen profile.</span>
            <Link href="/auth" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
              Sign In
            </Link>
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            searchDishes();
          }}
          className="card-surface rounded-2xl p-4 grid sm:grid-cols-4 gap-3"
        >
          <div className="sm:col-span-2 relative">
            <Search className="w-4 h-4 text-stone-400 absolute left-3 top-2.5" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. spicy paneer, light jain, dessert..."
              className="w-full pl-9 pr-3 py-2 rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent text-xs"
            />
          </div>
          <select
            value={city}
            onChange={(e) => setCity(e.target.value)}
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          >
            {["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"].map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <div className="flex gap-2">
            <input
              type="number"
              value={maxPrice}
              onChange={(e) => setMaxPrice(e.target.value)}
              placeholder="Max ₹"
              className="w-24 rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={!token || loading}
              className="flex-1 px-3 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold"
            >
              {loading ? "..." : "Explore"}
            </button>
          </div>
        </form>

        <ErrorBanner message={error} />

        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {items.map((item) => (
            <div key={item.dish_id} className="card-surface rounded-2xl p-4 flex flex-col justify-between gap-3 text-xs">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <Link href={`/restaurants/${item.restaurant_id}`} className="text-[11px] text-brand-600 hover:underline font-medium">
                      {item.restaurant_name}
                    </Link>
                    <h3 className="font-bold text-sm">
                      <Link href={`/dishes/${item.dish_id}`} className="hover:text-brand-600 hover:underline">
                        {item.dish_name}
                      </Link>
                    </h3>
                  </div>
                  <SafetyBadge status={item.safety_status} />
                </div>
                <div className="flex items-center gap-3 mt-2">
                  <DietBadge vegType={item.veg_type} jain={item.jain_friendly} />
                  <span>Spice {item.spice_level}/5</span>
                  <span>{item.eta_minutes} min</span>
                </div>
                <p className="text-[11px] text-stone-500 mt-2">{item.reason}</p>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-stone-100 dark:border-stone-800">
                <span className="font-bold text-sm">₹{item.price}</span>
                <button
                  type="button"
                  onClick={() => addDish(item)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-500 text-white font-semibold"
                >
                  <Plus className="w-3 h-3" /> Add
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
