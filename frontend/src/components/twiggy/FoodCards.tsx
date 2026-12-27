"use client";

import React from "react";
import { Clock, PlusCircle } from "lucide-react";
import { DietBadge, SafetyBadge } from "@/components/ui";
import type { TwiggyRecommendation } from "@/hooks/useTwiggy";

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
    <div className="grid sm:grid-cols-2 gap-2.5 w-full max-w-2xl">
      {items.slice(0, 4).map((item) => (
        <div
          key={item.dish_id}
          className="card-surface rounded-xl p-3 text-xs flex flex-col justify-between gap-2"
        >
          <div>
            <div className="flex items-start justify-between gap-2">
              <div className="font-bold text-sm">{item.dish_name}</div>
              <SafetyBadge status={item.safety_status || "PASS"} />
            </div>
            <div className="text-stone-500 dark:text-stone-400 mt-0.5">
              {item.restaurant_name} · {item.cuisine}
            </div>
            <div className="flex flex-wrap items-center gap-2 mt-1.5">
              <DietBadge vegType={item.veg_type} jain={item.jain_friendly} />
              <span className="inline-flex items-center gap-1 text-stone-500">
                <Clock className="w-3 h-3" /> {item.eta_minutes}m
              </span>
              {item.cross_contamination_status === "UNKNOWN" && (
                <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300 text-[10px] font-semibold">
                  Cross-contam: UNKNOWN
                </span>
              )}
            </div>
            {item.reason && <div className="text-[11px] text-stone-500 mt-1.5 line-clamp-2">{item.reason}</div>}
          </div>
          <div className="flex items-center justify-between pt-2 border-t border-stone-100 dark:border-stone-800">
            <span className="font-bold text-sm">₹{item.price}</span>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onProposeAdd(item.dish_id)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white font-semibold"
            >
              <PlusCircle className="w-3.5 h-3.5" /> Propose Add
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
