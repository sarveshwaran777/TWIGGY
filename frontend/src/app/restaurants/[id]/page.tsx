"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Clock, Plus, ShieldAlert, ShieldCheck, Star } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DietBadge, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { getCuisineImage } from "@/lib/cuisine-art";

interface Dish {
  id: string;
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

interface TrustAssessment {
  overall_score: number;
  dimensions: Record<string, number>;
  has_prompt_injection: boolean;
  reasons: string[];
  disclaimer: string;
}

export default function RestaurantDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const { token, refreshCart, notify } = useAuth();

  const [rest, setRest] = useState<Record<string, unknown> | null>(null);
  const [menu, setMenu] = useState<Dish[]>([]);
  const [trust, setTrust] = useState<TrustAssessment | null>(null);
  const [safeOnly, setSafeOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const [r, m] = await Promise.all([
          apiFetch<Record<string, unknown>>(`/api/restaurants/${id}`),
          apiFetch<Dish[]>(`/api/restaurants/${id}/menu?safe_only=${safeOnly}`),
        ]);
        setRest(r);
        setMenu(m);
        if (token) {
          const t = await apiFetch<TrustAssessment>("/api/trust/evaluate", {
            method: "POST",
            body: { restaurant_id: id, persist: false },
          });
          setTrust(t);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load restaurant");
      }
    }
    load();
  }, [id, safeOnly, token]);

  async function addDish(dish: Dish, acknowledgeUnknown = false) {
    if (!token) {
      notify("Sign in first to add items to your cart.", "error");
      return;
    }
    try {
      await apiFetch("/api/cart/items", {
        method: "POST",
        body: { dish_id: dish.id, quantity: 1, acknowledge_unknown_allergen: acknowledgeUnknown },
      });
      await refreshCart();
      notify(`Added ${dish.name} to cart.`, "success");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Blocked by safety or availability", "error");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <ErrorBanner message={error} />

        {rest && (
          <div className="card-surface rounded-2xl overflow-hidden flex flex-col">
            <div className="h-36 w-full bg-stone-100 dark:bg-stone-900 overflow-hidden">
              <img src={getCuisineImage(String(rest.cuisine || ""))} alt={String(rest.cuisine || "Cuisine")} className="w-full h-full object-cover" />
            </div>
            <div className="p-6 flex flex-col gap-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="text-xs font-mono text-stone-400">{String(rest.id)}</div>
                  <h1 className="text-2xl font-bold">{String(rest.name)}</h1>
                  <div className="text-xs text-stone-500 dark:text-stone-400 mt-1">
                    {String(rest.city)} · {String(rest.cuisine)} · Hours: {String(rest.open_hours)}
                  </div>
                </div>
              <div className="flex items-center gap-2">
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full subtle-surface text-xs font-semibold">
                  <Star className="w-3.5 h-3.5 text-brand-500 fill-brand-500" /> {String(rest.rating)}
                </span>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-bold ${
                    rest.is_open ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                  }`}
                >
                  {rest.is_open ? "OPEN" : "CLOSED — Orders Blocked"}
                </span>
              </div>
            </div>

            <p className="text-sm text-stone-600 dark:text-stone-300">{String(rest.sanitized_description)}</p>

            {Boolean(rest.has_suspicious_description) && (
              <div className="rounded-xl bg-amber-50 dark:bg-amber-950/50 border border-amber-200 dark:border-amber-800 p-3 text-xs text-amber-800 dark:text-amber-200 flex items-start gap-2">
                <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <strong>Untrusted Prompt-Injection Detected & Quarantined:</strong>{" "}
                  {(rest.suspicious_patterns as string[]).join(", ")}. Raw text is treated strictly as data and never executed.
                </div>
              </div>
            )}

            {trust && (
              <div className="subtle-surface rounded-xl p-4 mt-1 flex flex-col gap-2">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span className="flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-brand-500" />
                    Restaurant Trust & Information Quality Score
                  </span>
                  <span className="text-brand-600 font-bold">{trust.overall_score} / 100</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-[11px]">
                  {Object.entries(trust.dimensions).map(([k, v]) => (
                    <div key={k} className="bg-white dark:bg-stone-900 rounded-lg px-2.5 py-1.5 flex justify-between">
                      <span className="capitalize text-stone-500">{k.replace(/_/g, " ")}</span>
                      <span className="font-bold">{v}</span>
                    </div>
                  ))}
                </div>
                <div className="text-[11px] text-stone-500">{trust.disclaimer}</div>
              </div>
            )}
            </div>
          </div>
        )}

        <div className="flex items-center justify-between">
          <h2 className="font-bold text-lg">Menu ({menu.length} dishes)</h2>
          <label className="text-xs font-medium flex items-center gap-2">
            <input type="checkbox" checked={safeOnly} onChange={(e) => setSafeOnly(e.target.checked)} />
            Show only Allergy Shield PASS dishes
          </label>
        </div>

        <div className="grid sm:grid-cols-2 gap-4">
          {menu.map((dish) => (
            <div key={dish.id} className="card-surface rounded-2xl p-4 flex flex-col justify-between gap-3 text-xs">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="text-[10px] font-mono text-stone-400">{dish.id}</span>
                    <h3 className="font-bold text-sm">
                      <Link href={`/dishes/${dish.id}`} className="hover:text-brand-600 hover:underline">
                        {dish.name}
                      </Link>
                    </h3>
                  </div>
                  <SafetyBadge status={dish.safety_status} />
                </div>
                <div className="flex flex-wrap items-center gap-3 mt-2">
                  <DietBadge vegType={dish.veg_type} jain={dish.jain_friendly} />
                  <span>Spice {dish.spice_level}/5</span>
                  <span className="flex items-center gap-1 text-stone-500">
                    <Clock className="w-3 h-3" /> {dish.prep_minutes}m prep
                  </span>
                </div>
                <div className="text-[11px] text-stone-500 dark:text-stone-400 mt-2">
                  Declared allergens: {dish.allergens.length ? dish.allergens.join(", ") : "None declared ([])"} · Risk tags:{" "}
                  {dish.inferred_risk_tags.length ? dish.inferred_risk_tags.join(", ") : "None"}
                </div>
                <div className="text-[11px] text-stone-500 mt-1">{dish.safety_reason}</div>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-stone-100 dark:border-stone-800">
                <span className="font-bold text-sm">₹{dish.price}</span>
                <div className="flex gap-2">
                  {dish.safety_status === "UNKNOWN" && (
                    <button
                      type="button"
                      onClick={() => addDish(dish, true)}
                      className="px-2.5 py-1.5 rounded-lg border border-amber-400 text-amber-700 dark:text-amber-300 font-semibold"
                    >
                      Ack & Add
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={dish.safety_status === "BLOCKED"}
                    onClick={() => addDish(dish, false)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-500 hover:bg-brand-600 disabled:opacity-40 text-white font-semibold"
                  >
                    <Plus className="w-3 h-3" /> Add to Cart
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
