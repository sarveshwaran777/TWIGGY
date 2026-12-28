"use client";

import React from "react";
import { Clock, Plus } from "lucide-react";
import { DietBadge, SafetyBadge } from "@/components/ui";
import type { TwiggyRecommendation } from "@/hooks/useTwiggy";
import { getCuisinePhoto } from "@/lib/cuisine-art";

export function FoodCards({
  items,
  disabled,
  onProposeAdd,
}: {
  items: TwiggyRecommendation[];
  disabled?: boolean;
  onProposeAdd: (dishId: string) => void;
}) {
  if (!items || items.length === 0) return null;

  return (
    <div className="grid w-full max-w-2xl gap-2.5 sm:grid-cols-2">
      {items.slice(0, 4).map((item) => (
        <div
          key={item.dish_id}
          className="group flex flex-col justify-between gap-2.5 overflow-hidden rounded-2xl border border-violet-100/90 bg-white/95 p-3 text-xs shadow-sm backdrop-blur transition hover:-translate-y-0.5 hover:shadow-md dark:border-violet-900/40 dark:bg-stone-900/90"
        >
          <div className="relative h-24 w-full overflow-hidden rounded-xl bg-gradient-to-br from-violet-100 via-purple-50 to-indigo-100 dark:from-violet-950/60 dark:to-stone-900">
            <img
              src={getCuisinePhoto(item.cuisine)}
              alt={item.dish_name}
              className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
            />
            <div className="absolute left-2 top-2">
              <SafetyBadge status={item.safety_status || "PASS"} />
            </div>
            <span className="absolute bottom-2 right-2 rounded-full bg-white/90 px-2 py-0.5 text-[11px] font-bold text-stone-900 shadow-sm dark:bg-stone-950/85 dark:text-stone-100">
              ₹{item.price}
            </span>
          </div>

          <div className="px-0.5">
            <div className="text-[13.5px] font-bold leading-snug text-stone-900 dark:text-stone-100">
              {item.dish_name}
            </div>
            <div className="mt-0.5 text-[11.5px] text-stone-500 dark:text-stone-400">
              {item.restaurant_name} · {item.cuisine}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1.5">
              <DietBadge vegType={item.veg_type} jain={item.jain_friendly} />
              <span className="inline-flex items-center gap-1 text-[11px] text-stone-500 dark:text-stone-400">
                <Clock className="h-3 w-3" /> {item.eta_minutes}m
              </span>
              {item.cross_contamination_status === "UNKNOWN" && (
                <span className="rounded-md bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                  Cross-contam: UNKNOWN
                </span>
              )}
            </div>
            {item.reason && (
              <div className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-stone-500 dark:text-stone-400">
                {item.reason}
              </div>
            )}
          </div>

          <button
            type="button"
            disabled={disabled}
            onClick={() => onProposeAdd(item.dish_id)}
            className="inline-flex w-full items-center justify-center gap-1 rounded-xl bg-gradient-to-r from-violet-600 to-purple-600 px-3 py-2 text-[11px] font-semibold text-white shadow-sm transition hover:brightness-110 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" /> Propose Add
          </button>
        </div>
      ))}
    </div>
  );
}
