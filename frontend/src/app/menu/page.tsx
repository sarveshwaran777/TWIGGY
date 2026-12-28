"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Clock, Flame, Plus, Search, Store } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { PostLoginFilterBar } from "@/components/PostLoginFilterBar";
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
  const [query, setQuery] = useState("popular dishes");
  const [maxPrice, setMaxPrice] = useState<string>("500");
  const [city, setCity] = useState(profile?.city || "Bengaluru");
  const [cuisine, setCuisine] = useState("");
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function searchDishes(cityOverride?: string) {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const effCity = cityOverride ?? city;
      const res = await apiFetch<{ recommendations: RecommendationItem[] }>("/api/intelligence/recommend", {
        method: "POST",
        body: {
          query,
          city: effCity,
          cuisine: cuisine || null,
          max_budget: maxPrice ? Number(maxPrice) : null,
          limit: 30,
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
    if (profile?.default_budget) setMaxPrice(String(profile.default_budget));
    if (token) void searchDishes(profile?.city);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, profile?.city, profile?.diet, profile?.default_budget, profile?.allergens?.join(","), cuisine]);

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
      <div className="flex flex-col gap-6">
        <div>
          <div className="eyebrow">Menu</div>
          <h1 className="page-title mt-2">Explore All Dishes</h1>
          <p className="page-subtitle">
            Filter dishes by your diet, spice level, budget, and allergen profile.
          </p>
        </div>

        {!token && (
          <div className="card-surface flex flex-wrap items-center justify-between gap-3 rounded-2xl p-5">
            <span className="text-sm text-stone-600 dark:text-stone-300">
              Sign in to evaluate cross-restaurant dishes against your diet &amp; allergen profile.
            </span>
            <Link href="/auth" className="btn-primary">
              Sign in
            </Link>
          </div>
        )}

        <PostLoginFilterBar />

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void searchDishes();
          }}
          className="card-surface grid gap-3 rounded-2xl p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-5"
        >
          <label className="field-label sm:col-span-2">
            What are you craving?
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. spicy paneer, biryani, jain, dessert..."
                className="input-field pl-9"
              />
            </div>
          </label>
          <label className="field-label">
            City
            <select value={city} onChange={(e) => setCity(e.target.value)} className="input-field">
              {["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"].map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <label className="field-label">
            Cuisine
            <select value={cuisine} onChange={(e) => setCuisine(e.target.value)} className="input-field">
              <option value="">All Cuisines</option>
              {["South Indian", "North Indian", "Chinese", "Biryani", "Street Food", "Healthy", "Desserts", "Seafood"].map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-end gap-2">
            <label className="field-label min-w-0 flex-1">
              Max price (₹)
              <input
                type="number"
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                placeholder="Max ₹"
                className="input-field"
              />
            </label>
            <button type="submit" disabled={!token || loading} className="btn-primary h-[38px] px-5">
              {loading ? "Searching..." : "Explore"}
            </button>
          </div>
        </form>

        <ErrorBanner message={error} />

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((item) => (
            <div
              key={item.dish_id}
              className="card-surface hover-lift flex flex-col justify-between gap-3 rounded-2xl p-4 text-xs"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <Link
                      href={`/restaurants/${item.restaurant_id}`}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-brand-600 hover:underline dark:text-brand-400"
                    >
                      <Store className="h-3 w-3" /> {item.restaurant_name}
                    </Link>
                    <h3 className="mt-1 font-display text-[19px] font-semibold leading-tight tracking-tight">
                      <Link href={`/dishes/${item.dish_id}`} className="hover:text-brand-700 dark:hover:text-brand-300">
                        {item.dish_name}
                      </Link>
                    </h3>
                  </div>
                  <SafetyBadge status={item.safety_status} />
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11.5px] text-stone-500 dark:text-stone-400">
                  <DietBadge vegType={item.veg_type} jain={item.jain_friendly} />
                  <span className="inline-flex items-center gap-1">
                    <Flame className="h-3 w-3 text-brand-500" /> Spice {item.spice_level}/5
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3" /> {item.eta_minutes} min
                  </span>
                </div>
                <p className="mt-2.5 line-clamp-2 text-[11.5px] leading-relaxed text-stone-500 dark:text-stone-400">
                  {item.reason}
                </p>
              </div>
              <div className="flex items-center justify-between border-t border-stone-100 pt-3 dark:border-stone-800">
                <span className="text-base font-bold tabular-nums">₹{item.price}</span>
                <button
                  type="button"
                  onClick={() => addDish(item)}
                  className="inline-flex items-center gap-1 rounded-xl bg-stone-900 px-3 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-brand-600 dark:bg-brand-500"
                >
                  <Plus className="h-3.5 w-3.5" /> Add to cart
                </button>
              </div>
            </div>
          ))}
        </div>

        {!loading && token && items.length === 0 && (
          <div className="card-surface flex flex-col items-center gap-2 rounded-2xl px-6 py-12 text-center">
            <Search className="h-6 w-6 text-stone-300" />
            <div className="font-display text-lg font-semibold">No matching dishes yet</div>
            <p className="text-xs text-stone-500">Try a broader query or raise the max price.</p>
          </div>
        )}
      </div>
    </AppShell>
  );
}
