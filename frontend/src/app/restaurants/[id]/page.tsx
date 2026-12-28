"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ChevronLeft, Clock, Plus, ShieldAlert, ShieldCheck, Star } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DietBadge, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { getCuisinePhoto } from "@/lib/cuisine-art";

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
      <div className="flex flex-col gap-6">
        <Link
          href="/restaurants"
          className="inline-flex w-fit items-center gap-1 text-xs font-semibold text-stone-500 transition hover:text-brand-600 dark:text-stone-400"
        >
          <ChevronLeft className="h-3.5 w-3.5" /> Back to restaurants
        </Link>

        <ErrorBanner message={error} />

        {rest && (
          <div className="card-surface overflow-hidden rounded-3xl">
            <div className="relative h-44 w-full overflow-hidden bg-stone-100 dark:bg-stone-900 sm:h-52">
              <img
                src={getCuisinePhoto(String(rest.cuisine || ""))}
                alt={String(rest.cuisine || "Cuisine")}
                className="h-full w-full object-cover"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-black/45 via-black/5 to-transparent" />
              <div className="absolute bottom-4 left-5 right-5 flex flex-wrap items-end justify-between gap-2">
                <span className="rounded-full border border-white/25 bg-black/35 px-3 py-1 text-[11px] font-semibold text-white backdrop-blur">
                  {String(rest.cuisine)}
                </span>
                <span
                  className={`rounded-full px-3 py-1 text-[11px] font-bold shadow-sm backdrop-blur ${
                    rest.is_open ? "bg-emerald-500/90 text-white" : "bg-rose-600/90 text-white"
                  }`}
                >
                  {rest.is_open ? "OPEN" : "CLOSED — Orders Blocked"}
                </span>
              </div>
            </div>

            <div className="flex flex-col gap-4 p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="font-mono text-[11px] text-stone-400">{String(rest.id)}</div>
                  <h1 className="font-display text-3xl font-semibold tracking-tight">{String(rest.name)}</h1>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-stone-500 dark:text-stone-400">
                    <span>{String(rest.city)}</span>
                    <span className="text-stone-300 dark:text-stone-700">·</span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" /> {String(rest.open_hours)}
                    </span>
                  </div>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-bold text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300">
                  <Star className="h-3.5 w-3.5 fill-amber-500 text-amber-500" /> {String(rest.rating)}
                </span>
              </div>

              <p className="max-w-3xl text-sm leading-relaxed text-stone-600 dark:text-stone-300">
                {String(rest.sanitized_description)}
              </p>

              {Boolean(rest.has_suspicious_description) && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs leading-relaxed text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <strong>Untrusted prompt-injection detected &amp; quarantined:</strong>{" "}
                    {(rest.suspicious_patterns as string[]).join(", ")}. Raw text is treated strictly as data and never
                    executed.
                  </div>
                </div>
              )}

              {trust && (
                <div className="subtle-surface flex flex-col gap-3 rounded-2xl p-4">
                  <div className="flex items-center justify-between text-xs font-semibold">
                    <span className="flex items-center gap-1.5">
                      <ShieldCheck className="h-4 w-4 text-emerald-600" />
                      Restaurant trust &amp; information quality score
                    </span>
                    <span className="font-display text-lg font-semibold text-brand-600 dark:text-brand-400">
                      {trust.overall_score} / 100
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-3">
                    {Object.entries(trust.dimensions).map(([k, v]) => (
                      <div
                        key={k}
                        className="flex justify-between rounded-lg border border-stone-200/70 bg-white px-2.5 py-1.5 dark:border-stone-800 dark:bg-stone-900"
                      >
                        <span className="capitalize text-stone-500 dark:text-stone-400">{k.replace(/_/g, " ")}</span>
                        <span className="font-bold">{v}</span>
                      </div>
                    ))}
                  </div>
                  <div className="text-[11px] text-stone-500 dark:text-stone-400">{trust.disclaimer}</div>
                </div>
              )}
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="eyebrow">Menu</div>
            <h2 className="mt-1.5 font-display text-2xl font-semibold tracking-tight">{menu.length} dishes</h2>
          </div>
          <label className="chip cursor-pointer bg-white text-[11.5px] dark:bg-stone-900">
            <input
              type="checkbox"
              checked={safeOnly}
              onChange={(e) => setSafeOnly(e.target.checked)}
              className="h-3.5 w-3.5 rounded accent-brand-600"
            />
            Only Allergy Shield PASS dishes
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {menu.map((dish) => (
            <div key={dish.id} className="card-surface hover-lift flex flex-col justify-between gap-3 rounded-2xl p-4 text-xs">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="font-mono text-[10px] text-stone-400">{dish.id}</span>
                    <h3 className="font-display text-[19px] font-semibold leading-tight tracking-tight">
                      <Link href={`/dishes/${dish.id}`} className="hover:text-brand-700 dark:hover:text-brand-300">
                        {dish.name}
                      </Link>
                    </h3>
                  </div>
                  <SafetyBadge status={dish.safety_status} />
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11.5px] text-stone-600 dark:text-stone-300">
                  <DietBadge vegType={dish.veg_type} jain={dish.jain_friendly} />
                  <span>Spice {dish.spice_level}/5</span>
                  <span className="inline-flex items-center gap-1 text-stone-500 dark:text-stone-400">
                    <Clock className="h-3 w-3" /> {dish.prep_minutes}m prep
                  </span>
                </div>
                <div className="mt-2.5 text-[11px] leading-relaxed text-stone-500 dark:text-stone-400">
                  Declared allergens: {dish.allergens.length ? dish.allergens.join(", ") : "None declared"} · Risk tags:{" "}
                  {dish.inferred_risk_tags.length ? dish.inferred_risk_tags.join(", ") : "None"}
                </div>
                <div className="mt-1 text-[11px] leading-relaxed text-stone-500 dark:text-stone-400">
                  {dish.safety_reason}
                </div>
              </div>
              <div className="flex items-center justify-between border-t border-stone-100 pt-3 dark:border-stone-800">
                <span className="text-base font-bold tabular-nums">₹{dish.price}</span>
                <div className="flex gap-2">
                  {dish.safety_status === "UNKNOWN" && (
                    <button
                      type="button"
                      onClick={() => addDish(dish, true)}
                      className="rounded-lg border border-amber-300 px-2.5 py-1.5 text-[11.5px] font-semibold text-amber-700 transition hover:bg-amber-50 dark:border-amber-800 dark:text-amber-300"
                    >
                      Ack &amp; Add
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={dish.safety_status === "BLOCKED"}
                    onClick={() => addDish(dish, false)}
                    className="inline-flex items-center gap-1 rounded-lg bg-stone-900 px-3 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-40 dark:bg-brand-500"
                  >
                    <Plus className="h-3.5 w-3.5" /> Add to Cart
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
