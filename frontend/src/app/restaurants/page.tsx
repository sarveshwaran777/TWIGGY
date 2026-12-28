"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Clock, MapPin, Search, ShieldAlert, Star } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { PostLoginFilterBar } from "@/components/PostLoginFilterBar";
import { ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { getCuisinePhoto } from "@/lib/cuisine-art";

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
const DIET_FILTERS = [
  { value: "", label: "Profile / All Diets" },
  { value: "all", label: "All Food" },
  { value: "veg", label: "Veg Only" },
  { value: "nonveg", label: "Non-Veg" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
];

export default function RestaurantsPage() {
  const { profile } = useAuth();
  const [city, setCity] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [dietFilter, setDietFilter] = useState("");
  const [search, setSearch] = useState("");
  const [minRating, setMinRating] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [items, setItems] = useState<Restaurant[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const didInit = useRef(false);

  async function load(overrides?: { city?: string; cuisine?: string; search?: string; diet?: string }) {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      const effCity = overrides?.city !== undefined ? overrides.city : city;
      const effCuisine = overrides?.cuisine !== undefined ? overrides.cuisine : cuisine;
      const effSearch = overrides?.search !== undefined ? overrides.search : search;
      const effDiet = overrides?.diet !== undefined ? overrides.diet : dietFilter;
      if (effCity) qs.set("city", effCity);
      if (effCuisine) qs.set("cuisine", effCuisine);
      if (effDiet) qs.set("diet", effDiet);
      if (effSearch) qs.set("search", effSearch);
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
    const sp = new URLSearchParams(window.location.search);
    const qCity = sp.get("city") || "";
    const qCuisine = sp.get("cuisine") || "";
    const qSearch = sp.get("search") || "";
    const qDiet = sp.get("diet") || "";
    if (qCity) setCity(qCity);
    if (qCuisine) setCuisine(qCuisine);
    if (qSearch) setSearch(qSearch);
    if (qDiet) setDietFilter(qDiet);
    didInit.current = true;
    load({ city: qCity, cuisine: qCuisine, search: qSearch, diet: qDiet });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!didInit.current) return;
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city, cuisine, dietFilter, minRating, maxPrice, maxEta, openOnly, profile?.diet, profile?.allergens?.join(",")]);

  return (
    <AppShell>
      <div className="flex flex-col gap-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="eyebrow">Explore</div>
            <h1 className="page-title mt-2">Local Restaurants</h1>
            <p className="page-subtitle">
              Discover fresh kitchens across 6 cities.
            </p>
          </div>
          {!loading && (
            <div className="chip bg-white dark:bg-stone-900">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              {items.length} {items.length === 1 ? "place" : "places"} found
            </div>
          )}
        </div>

        <PostLoginFilterBar />

        <form
          onSubmit={(e) => {
            e.preventDefault();
            load();
          }}
          className="card-surface rounded-2xl p-4 sm:p-5"
        >
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="field-label sm:col-span-2">
              Search
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Restaurant name or cuisine..."
                  className="input-field pl-9"
                />
              </div>
            </label>
            <label className="field-label">
              City
              <select value={city} onChange={(e) => setCity(e.target.value)} className="input-field">
                <option value="">All cities (6)</option>
                {CITIES.filter(Boolean).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-label">
              Cuisine
              <select value={cuisine} onChange={(e) => setCuisine(e.target.value)} className="input-field">
                <option value="">All cuisines</option>
                {CUISINES.filter(Boolean).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-label">
              Diet
              <select value={dietFilter} onChange={(e) => setDietFilter(e.target.value)} className="input-field">
                {DIET_FILTERS.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-label">
              Rating
              <select
                value={minRating}
                onChange={(e) => setMinRating(e.target.value)}
                aria-label="Minimum Rating"
                className="input-field"
              >
                <option value="">Any rating</option>
                <option value="3.5">3.5 and above</option>
                <option value="4.0">4.0 and above</option>
                <option value="4.3">4.3 and above</option>
              </select>
            </label>
            <label className="field-label">
              Price
              <select
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                aria-label="Maximum Dish Price"
                className="input-field"
              >
                <option value="">Any price</option>
                <option value="200">Dishes under ₹200</option>
                <option value="350">Dishes under ₹350</option>
                <option value="500">Dishes under ₹500</option>
              </select>
            </label>
            <label className="field-label">
              Delivery time
              <select
                value={maxEta}
                onChange={(e) => setMaxEta(e.target.value)}
                aria-label="Maximum Delivery Time"
                className="input-field"
              >
                <option value="">Any time</option>
                <option value="30">Within 30 min</option>
                <option value="35">Within 35 min</option>
                <option value="45">Within 45 min</option>
              </select>
            </label>
            <div className="flex items-end justify-between gap-3 sm:col-span-1 lg:col-span-4">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-stone-600 dark:text-stone-300">
                <input
                  type="checkbox"
                  checked={openOnly}
                  onChange={(e) => setOpenOnly(e.target.checked)}
                  className="h-4 w-4 rounded border-stone-300 accent-brand-600"
                />
                Open now only
              </label>
              <button type="submit" className="btn-primary">
                <Search className="h-3.5 w-3.5" /> Search
              </button>
            </div>
          </div>
        </form>

        <ErrorBanner message={error} />

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <div key={n} className="card-surface overflow-hidden rounded-3xl">
                <div className="skeleton h-36 w-full" />
                <div className="flex flex-col gap-2.5 p-4">
                  <div className="skeleton h-4 w-2/3 rounded-md" />
                  <div className="skeleton h-3 w-1/2 rounded-md" />
                  <div className="skeleton h-3 w-full rounded-md" />
                </div>
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="card-surface flex flex-col items-center gap-2 rounded-2xl px-6 py-14 text-center">
            <Search className="h-6 w-6 text-stone-300" />
            <div className="font-display text-lg font-semibold">No restaurants match these filters</div>
            <p className="text-xs text-stone-500">Try widening the city, cuisine, or price range.</p>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((r) => (
              <Link
                key={r.id}
                href={`/restaurants/${r.id}`}
                className="card-surface hover-lift group flex flex-col overflow-hidden rounded-3xl"
              >
                <div className="relative h-36 w-full overflow-hidden bg-stone-100 dark:bg-stone-900">
                  <img
                    src={getCuisinePhoto(r.cuisine)}
                    alt={r.cuisine}
                    className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.04]"
                  />
                  <div className="absolute inset-0 bg-gradient-to-t from-black/35 via-transparent to-transparent" />
                  <span
                    className={`absolute left-3 top-3 rounded-full px-2.5 py-1 text-[10px] font-bold shadow-sm backdrop-blur ${
                      r.is_open
                        ? "bg-emerald-500/90 text-white"
                        : "bg-stone-800/85 text-stone-100"
                    }`}
                  >
                    {r.is_open ? "OPEN NOW" : "CLOSED"}
                  </span>
                  <span className="absolute right-3 top-3 rounded-full bg-white/90 px-2.5 py-1 text-[10.5px] font-bold text-stone-800 shadow-sm backdrop-blur">
                    ★ {r.rating}
                  </span>
                  <span className="absolute bottom-3 left-3 rounded-full border border-white/25 bg-black/35 px-2.5 py-0.5 text-[10.5px] font-semibold text-white backdrop-blur">
                    {r.cuisine}
                  </span>
                </div>

                <div className="flex flex-1 flex-col justify-between gap-3 p-4">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="font-display text-[19px] font-semibold leading-tight tracking-tight group-hover:text-brand-700 dark:group-hover:text-brand-300">
                        {r.name}
                      </h3>
                      <span className="mt-0.5 shrink-0 font-mono text-[10px] text-stone-400">{r.id}</span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-stone-500 dark:text-stone-400">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3 w-3" /> {r.city}
                      </span>
                      <span className="text-stone-300 dark:text-stone-700">·</span>
                      <span className="font-semibold text-emerald-700 dark:text-emerald-400">
                        {"₹".repeat(r.price_band)}
                      </span>
                    </div>
                    <p className="mt-2 line-clamp-2 text-[12.5px] leading-relaxed text-stone-600 dark:text-stone-300">
                      {r.sanitized_description}
                    </p>
                    {r.has_suspicious_description && (
                      <div className="mt-2.5 inline-flex items-center gap-1 rounded-lg bg-amber-100 px-2 py-1 text-[10px] font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                        <ShieldAlert className="h-3 w-3" /> Prompt injection neutralized
                      </div>
                    )}
                  </div>
                  <div className="flex items-center justify-between border-t border-stone-100 pt-3 text-[11.5px] dark:border-stone-800">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-stone-600 dark:text-stone-300">
                      <Clock className="h-3.5 w-3.5 text-brand-500" /> {r.eta_minutes ?? 25} min
                    </span>
                    <span className="inline-flex items-center gap-1 font-semibold text-brand-600 dark:text-brand-400">
                      View menu <ArrowUpRight className="h-3.5 w-3.5" />
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
