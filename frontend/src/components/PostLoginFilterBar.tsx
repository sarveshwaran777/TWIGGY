"use client";

import React, { useState } from "react";
import { Filter, MapPin, ShieldCheck, SlidersHorizontal, Wallet } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

const DIET_OPTIONS = [
  { value: "all", label: "All Food" },
  { value: "veg", label: "Veg" },
  { value: "nonveg", label: "Non-Veg" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
] as const;

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const BUDGET_PRESETS = [300, 500, 1000, 2000, 5000];
const COMMON_ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish", "fish"];

export function PostLoginFilterBar({ compact = false }: { compact?: boolean }) {
  const { token, profile, refreshProfile, notify } = useAuth();
  const [saving, setSaving] = useState(false);
  const [showAllergens, setShowAllergens] = useState(false);

  if (!token || !profile) return null;

  async function updateFilter(patch: {
    diet?: "all" | "veg" | "nonveg" | "jain" | "eggetarian";
    city?: string;
    default_budget?: number;
    allergens?: string[];
  }) {
    setSaving(true);
    try {
      await apiFetch("/api/v1/profile", {
        method: "PATCH",
        body: patch,
      });
      await refreshProfile();
      if (patch.diet) {
        notify(
          patch.diet === "all"
            ? "Diet filter cleared — showing all food."
            : `Diet filter set to ${patch.diet.toUpperCase()}.`,
          "success"
        );
      } else if (patch.city) {
        notify(`Delivery city switched to ${patch.city}.`, "info");
      } else if (patch.default_budget !== undefined) {
        notify(`Budget filter set to ₹${patch.default_budget}.`, "info");
      }
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to update filter", "error");
    } finally {
      setSaving(false);
    }
  }

  function toggleAllergen(alg: string) {
    if (!profile) return;
    const next = profile.allergens.includes(alg)
      ? profile.allergens.filter((a) => a !== alg)
      : [...profile.allergens, alg];
    void updateFilter({ allergens: next });
  }

  return (
    <div
      className={`rounded-2xl border border-stone-200/90 bg-white/85 shadow-sm backdrop-blur dark:border-stone-800 dark:bg-stone-900/80 ${
        compact ? "p-3" : "p-4"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">
            <Filter className="h-3.5 w-3.5 text-red-600 dark:text-red-400" /> Diet Filter:
          </span>
          {DIET_OPTIONS.map((opt) => {
            const active = profile.diet === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                disabled={saving}
                onClick={() => void updateFilter({ diet: opt.value })}
                className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                  active
                    ? "bg-red-600 text-white shadow-sm"
                    : "border border-stone-200 bg-white text-stone-700 hover:border-red-300 hover:text-red-600 dark:border-stone-700 dark:bg-stone-950 dark:text-stone-200"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
          {profile.diet === "all" && (
            <span className="ml-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10.5px] font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
              Decide diet filter anytime
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1 rounded-xl border border-stone-200 bg-white px-2.5 py-1 text-xs font-semibold text-stone-700 dark:border-stone-700 dark:bg-stone-950 dark:text-stone-200">
            <MapPin className="h-3.5 w-3.5 text-red-500" />
            <select
              aria-label="Filter city"
              disabled={saving}
              value={profile.city}
              onChange={(e) => void updateFilter({ city: e.target.value })}
              className="bg-transparent outline-none"
            >
              {CITIES.map((c) => (
                <option key={c} value={c} className="bg-white text-stone-900 dark:bg-stone-900 dark:text-white">
                  {c}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 rounded-xl border border-stone-200 bg-white px-2.5 py-1 text-xs font-semibold text-stone-700 dark:border-stone-700 dark:bg-stone-950 dark:text-stone-200">
            <Wallet className="h-3.5 w-3.5 text-amber-500" />
            <select
              aria-label="Filter budget"
              disabled={saving}
              value={
                BUDGET_PRESETS.includes(profile.default_budget)
                  ? String(profile.default_budget)
                  : String(profile.default_budget)
              }
              onChange={(e) => void updateFilter({ default_budget: Number(e.target.value) })}
              className="bg-transparent outline-none"
            >
              {!BUDGET_PRESETS.includes(profile.default_budget) && (
                <option value={String(profile.default_budget)} className="bg-white text-stone-900 dark:bg-stone-900 dark:text-white">
                  ₹{profile.default_budget} budget
                </option>
              )}
              {BUDGET_PRESETS.map((b) => (
                <option key={b} value={String(b)} className="bg-white text-stone-900 dark:bg-stone-900 dark:text-white">
                  Up to ₹{b}
                </option>
              ))}
            </select>
          </label>

          <button
            type="button"
            onClick={() => setShowAllergens((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-xl border px-2.5 py-1 text-xs font-semibold transition ${
              profile.allergens.length > 0
                ? "border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/50 dark:text-rose-200"
                : "border-stone-200 bg-white text-stone-700 hover:border-stone-300 dark:border-stone-700 dark:bg-stone-950 dark:text-stone-200"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Allergens {profile.allergens.length > 0 ? `(${profile.allergens.length})` : ""}
            <SlidersHorizontal className="ml-0.5 h-3 w-3 opacity-70" />
          </button>
        </div>
      </div>

      {showAllergens && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-stone-100 pt-2.5 dark:border-stone-800">
          <span className="mr-1 text-[11px] font-semibold text-stone-500 dark:text-stone-400">Exclude allergens:</span>
          {COMMON_ALLERGENS.map((alg) => {
            const active = profile.allergens.includes(alg);
            return (
              <button
                key={alg}
                type="button"
                disabled={saving}
                onClick={() => toggleAllergen(alg)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize transition ${
                  active
                    ? "border-rose-600 bg-rose-600 text-white"
                    : "border-stone-200 text-stone-600 hover:border-rose-300 dark:border-stone-700 dark:text-stone-300"
                }`}
              >
                {alg.replace("_", " ")}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
