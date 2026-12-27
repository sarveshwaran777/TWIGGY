"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Clock, Flame, Plus, RefreshCw, ShieldAlert, ShieldCheck, Star } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DietBadge, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { getCuisineImage } from "@/lib/cuisine-art";

interface DishDetail {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  inferred_risk_tags: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  safety_status: string;
  cross_contamination_status: string;
  safety_reason: string;
}

interface RestaurantBrief {
  id: string;
  cuisine: string;
  city: string;
  is_open: boolean;
  has_suspicious_description: boolean;
}

export default function DishDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { token, refreshCart, notify } = useAuth();
  const [dish, setDish] = useState<DishDetail | null>(null);
  const [rest, setRest] = useState<RestaurantBrief | null>(null);
  const [qty, setQty] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      setError(null);
      try {
        const d = await apiFetch<DishDetail>(`/api/v1/dishes/${id}`);
        setDish(d);
        const r = await apiFetch<RestaurantBrief>(`/api/v1/restaurants/${d.restaurant_id}`);
        setRest(r);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load dish details");
      }
    }
    load();
  }, [id, token]);

  async function addToCart(ackUnknown = false) {
    if (!dish) return;
    if (!token) {
      notify("Sign in first to add dishes to your cart.", "error");
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/v1/cart/items", {
        method: "POST",
        body: { dish_id: dish.id, quantity: qty, acknowledge_unknown_allergen: ackUnknown },
      });
      await refreshCart();
      notify(`Added ${qty}x ${dish.name} to cart.`, "success");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Blocked by safety or restaurant availability", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell>
      <div className="max-w-3xl mx-auto flex flex-col gap-5">
        <div className="flex items-center justify-between">
          <Link href={dish ? `/restaurants/${dish.restaurant_id}` : "/menu"} className="inline-flex items-center gap-1.5 text-xs font-semibold text-stone-500 hover:text-brand-600">
            <ArrowLeft className="w-3.5 h-3.5" /> Back to Menu
          </Link>
          <span className="text-xs font-mono text-stone-400">Dish ID: {id}</span>
        </div>

        <ErrorBanner message={error} />

        {dish && (
          <div className="card-surface rounded-2xl overflow-hidden flex flex-col">
            <div className="relative h-44 w-full bg-stone-100 dark:bg-stone-900">
              <img
                src={getCuisineImage(rest?.cuisine)}
                alt={rest?.cuisine || "Cuisine illustration"}
                className="w-full h-full object-cover"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-black/20 to-transparent flex items-end p-5">
                <div className="text-white flex-1">
                  <div className="text-xs opacity-85">{dish.restaurant_name} · {rest?.city || "Verified Partner"}</div>
                  <h1 className="text-2xl font-bold tracking-tight mt-0.5">{dish.name}</h1>
                </div>
                <SafetyBadge status={dish.safety_status} />
              </div>
            </div>

            <div className="p-6 flex flex-col gap-5">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-stone-200 dark:border-stone-800 pb-4">
                <div className="flex flex-wrap items-center gap-4 text-xs">
                  <DietBadge vegType={dish.veg_type} jain={dish.jain_friendly} />
                  <span className="inline-flex items-center gap-1 text-stone-600 dark:text-stone-300 font-medium">
                    <Flame className="w-3.5 h-3.5 text-brand-500" /> Spice {dish.spice_level}/5
                  </span>
                  <span className="inline-flex items-center gap-1 text-stone-600 dark:text-stone-300 font-medium">
                    <Clock className="w-3.5 h-3.5 text-brand-500" /> {dish.prep_minutes} min prep
                  </span>
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <Star className="w-3.5 h-3.5 text-brand-500 fill-brand-500" /> {dish.rating}
                  </span>
                </div>
                <div className="text-2xl font-bold text-brand-600">₹{dish.price}</div>
              </div>

              <div className="subtle-surface rounded-xl p-4 flex flex-col gap-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-brand-500" /> Allergy Shield Provenance Inspection
                  </span>
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-white dark:bg-stone-900 border border-stone-200 dark:border-stone-800">
                    Cross-contamination: {dish.cross_contamination_status}
                  </span>
                </div>
                <p className="text-stone-600 dark:text-stone-300">{dish.safety_reason}</p>
                <div className="grid sm:grid-cols-2 gap-2 pt-1 text-[11px]">
                  <div className="bg-white dark:bg-stone-900 rounded-lg p-2.5">
                    <span className="text-stone-400 block">Declared Allergens</span>
                    <strong>{dish.allergens.length ? dish.allergens.join(", ") : "None declared ([]) — not proof of safety"}</strong>
                  </div>
                  <div className="bg-white dark:bg-stone-900 rounded-lg p-2.5">
                    <span className="text-stone-400 block">Lexical / Ingredient Risk Tags</span>
                    <strong>{dish.inferred_risk_tags.length ? dish.inferred_risk_tags.join(", ") : "No lexical alerts inferred"}</strong>
                  </div>
                </div>
              </div>

              {rest && !rest.is_open && (
                <div className="rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 p-3 text-xs text-red-700 dark:text-red-300 flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 shrink-0" />
                  This restaurant is currently CLOSED and cannot accept new cart additions or orders.
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <div className="flex items-center gap-2">
                  <label className="text-xs font-medium text-stone-500">Quantity</label>
                  <select
                    value={qty}
                    onChange={(e) => setQty(Number(e.target.value))}
                    className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-1.5 text-xs font-semibold"
                  >
                    {[1, 2, 3, 4, 5].map((n) => (
                      <option key={n} value={n}>{n}</option>
                    ))}
                  </select>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Link
                    href="/substitutions"
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-stone-300 dark:border-stone-700 text-xs font-semibold hover:bg-stone-100 dark:hover:bg-stone-800 transition"
                  >
                    <RefreshCw className="w-3.5 h-3.5" /> Find Safer / Milder Substitutes
                  </Link>
                  {dish.safety_status === "UNKNOWN" && (
                    <button
                      type="button"
                      disabled={busy || Boolean(rest && !rest.is_open)}
                      onClick={() => addToCart(true)}
                      className="px-4 py-2 rounded-xl border border-amber-400 text-amber-700 dark:text-amber-300 text-xs font-semibold disabled:opacity-40"
                    >
                      Acknowledge UNKNOWN & Add
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy || dish.safety_status === "BLOCKED" || Boolean(rest && !rest.is_open)}
                    onClick={() => addToCart(false)}
                    className="inline-flex items-center gap-1.5 px-5 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-40 text-white text-xs font-semibold"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add to Cart
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
