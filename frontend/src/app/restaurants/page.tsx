"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Clock, Search, ShieldAlert, Star } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { getCuisineImage } from "@/lib/cuisine-art";

interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  sanitized_description: string;
  has_suspicious_description: boolean;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  eta_minutes: number | null;
  trust_score: number | null;
}

const CITIES = ["", "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const CUISINES = ["", "South Indian", "North Indian", "Chinese", "Biryani", "Street Food", "Healthy", "Desserts", "Seafood"];

export default function RestaurantsPage() {
  const [city, setCity] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [search, setSearch] = useState("");
  const [minRating, setMinRating] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [items, setItems] = useState<Restaurant[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (city) qs.set("city", city);
      if (cuisine) qs.set("cuisine", cuisine);
      if (search) qs.set("search", search);
      if (minRating) qs.set("min_rating", minRating);
      if (maxPrice) qs.set("max_price", maxPrice);
      if (maxEta) qs.set("max_eta", maxEta);
      if (openOnly) qs.set("is_open", "true");
      qs.set("limit", "120");
      const data = await apiFetch<Restaurant[]>(`/api/restaurants?${qs.toString()}`);
      setItems(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load restaurants");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, [city, cuisine, minRating, maxPrice, maxEta, openOnly]);

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Explore Restaurants</h1>
          <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
            120 dataset restaurants across 6 cities with sanitized descriptions and prompt-injection protection (non-commercial evaluation catalog).
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            load();
          }}
          className="card-surface rounded-2xl p-4 grid sm:grid-cols-2 lg:grid-cols-4 gap-3 items-center"
        >
          <div className="relative">
            <Search className="w-4 h-4 text-stone-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name or cuisine..."
              className="w-full pl-9 pr-3 py-2 rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent text-xs"
            />
          </div>
          <select
            value={city}
            onChange={(e) => setCity(e.target.value)}
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          >
            <option value="">All Cities (6)</option>
            {CITIES.filter(Boolean).map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <select
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          >
            <option value="">All Cuisines</option>
            {CUISINES.filter(Boolean).map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <select
            value={minRating}
            onChange={(e) => setMinRating(e.target.value)}
            aria-label="Minimum Rating"
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          >
            <option value="">Any Rating</option>
            <option value="3.5">Rating 3.5+</option>
            <option value="4.0">Rating 4.0+</option>
            <option value="4.3">Rating 4.3+</option>
          </select>
          <select
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            aria-label="Maximum Dish Price"
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          >
            <option value="">Any Price</option>
            <option value="200">Dishes under ₹200</option>
            <option value="350">Dishes under ₹350</option>
            <option value="500">Dishes under ₹500</option>
          </select>
          <select
            value={maxEta}
            onChange={(e) => setMaxEta(e.target.value)}
            aria-label="Maximum Delivery Time"
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          >
            <option value="">Any Delivery Time</option>
            <option value="30">Delivery ≤ 30 min</option>
            <option value="35">Delivery ≤ 35 min</option>
            <option value="45">Delivery ≤ 45 min</option>
          </select>
          <div className="flex items-center justify-between gap-2 sm:col-span-2 lg:col-span-3">
            <label className="text-xs flex items-center gap-1.5 font-medium">
              <input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />
              Open only
            </label>
            <button
              type="submit"
              className="px-3.5 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold"
            >
              Search
            </button>
          </div>
        </form>

        <ErrorBanner message={error} />

        {loading ? (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <div key={n} className="card-surface rounded-2xl p-5 h-40 animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {items.map((r) => (
              <Link
                key={r.id}
                href={`/restaurants/${r.id}`}
                className="card-surface rounded-2xl overflow-hidden hover:border-brand-400 transition flex flex-col justify-between gap-3"
              >
                <div>
                  <div className="h-24 w-full bg-stone-100 dark:bg-stone-900 overflow-hidden">
                    <img src={getCuisineImage(r.cuisine)} alt={r.cuisine} className="w-full h-full object-cover" />
                  </div>
                  <div className="p-4 pb-0">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="text-[10px] font-mono text-stone-400">{r.id}</span>
                        <h3 className="font-bold text-sm">{r.name}</h3>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          r.is_open
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                            : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300"
                        }`}
                      >
                        {r.is_open ? "OPEN" : "CLOSED"}
                      </span>
                    </div>
                    <div className="text-xs text-stone-500 dark:text-stone-400 mt-1">
                      {r.city} · {r.cuisine} · {"₹".repeat(r.price_band)}
                    </div>
                    <p className="text-xs text-stone-600 dark:text-stone-300 mt-2 line-clamp-2">
                      {r.sanitized_description}
                    </p>
                    {r.has_suspicious_description && (
                      <div className="mt-2 inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 text-[10px] font-semibold">
                        <ShieldAlert className="w-3 h-3" /> Prompt Injection Neutralized
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex items-center justify-between text-xs px-4 pb-4 pt-2 border-t border-stone-100 dark:border-stone-800">
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <Star className="w-3.5 h-3.5 text-brand-500 fill-brand-500" /> {r.rating}
                  </span>
                  <span className="inline-flex items-center gap-1 text-stone-500">
                    <Clock className="w-3.5 h-3.5" /> {r.eta_minutes ?? 25} min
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
