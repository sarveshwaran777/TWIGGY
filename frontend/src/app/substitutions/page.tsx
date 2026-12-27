"use client";

import React, { useEffect, useState } from "react";
import { ArrowRight, Check, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface SubResult {
  original_dish: { dish_id: string; name: string; restaurant_name: string; spice_level: number; price: number };
  candidates: Array<{
    candidate_record_id: string;
    candidate_dish_id: string;
    candidate_dish_name: string;
    restaurant_name: string;
    spice_level: number;
    price: number;
    price_delta: number;
    spice_delta: number;
    similarity_score: number;
    safety_status: string;
    comparison_summary: string;
  }>;
}

export default function SubstitutionsPage() {
  const { token, cart, refreshCart, notify } = useAuth();
  const [dishId, setDishId] = useState("D0001");
  const [reason, setReason] = useState("less spicy");
  const [result, setResult] = useState<SubResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (cart && cart.items.length > 0) {
      setDishId(cart.items[0].dish_id);
    }
  }, [cart]);

  async function searchSubs(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch<SubResult>("/api/substitutions/search", {
        method: "POST",
        body: { original_dish_id: dishId, request_reason: reason },
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Substitution search failed");
    } finally {
      setBusy(false);
    }
  }

  async function approveSub(recordId: string) {
    setBusy(true);
    try {
      await apiFetch(`/api/substitutions/${recordId}/approve`, {
        method: "POST",
        body: { replace_in_cart: true },
      });
      await refreshCart();
      notify("Approved substitution and updated your cart.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve substitution");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <RefreshCw className="w-6 h-6 text-brand-500" />
            Smart Dish Substitution Engine
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Side-by-side dietary & allergen-preserving alternatives. Your cart is updated ONLY after explicit approval.
          </p>
        </div>

        <ErrorBanner message={error} />

        <form onSubmit={searchSubs} className="card-surface rounded-2xl p-4 grid sm:grid-cols-3 gap-3">
          <input
            value={dishId}
            onChange={(e) => setDishId(e.target.value)}
            placeholder="Dish ID (e.g. D0001)"
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          />
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason (e.g. less spicy, cheaper, jain)"
            className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
          />
          <button
            type="submit"
            disabled={!token || busy}
            className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold"
          >
            {busy ? "Searching..." : "Find Safe Substitutes"}
          </button>
        </form>

        {result && (
          <div className="flex flex-col gap-4">
            <div className="subtle-surface rounded-2xl p-4 text-xs">
              <strong>Original Dish:</strong> {result.original_dish.name} ({result.original_dish.dish_id}) at{" "}
              {result.original_dish.restaurant_name} · Price ₹{result.original_dish.price} · Spice{" "}
              {result.original_dish.spice_level}/5
            </div>

            <div className="grid sm:grid-cols-2 gap-4">
              {result.candidates.map((c) => (
                <div key={c.candidate_record_id} className="card-surface rounded-2xl p-4 flex flex-col justify-between gap-3 text-xs">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="font-mono text-[10px] text-stone-400">{c.candidate_dish_id}</span>
                        <h3 className="font-bold text-sm">{c.candidate_dish_name}</h3>
                      </div>
                      <SafetyBadge status={c.safety_status} />
                    </div>
                    <div className="text-stone-500 mt-0.5">{c.restaurant_name}</div>
                    <div className="grid grid-cols-3 gap-2 mt-3 subtle-surface rounded-xl p-2 text-center">
                      <div>
                        <div className="text-[10px] text-stone-400">Price Delta</div>
                        <div className="font-bold">{c.price_delta >= 0 ? `+₹${c.price_delta}` : `-₹${Math.abs(c.price_delta)}`}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-stone-400">Spice Delta</div>
                        <div className="font-bold">{c.spice_delta > 0 ? `+${c.spice_delta}` : c.spice_delta}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-stone-400">Similarity</div>
                        <div className="font-bold">{Math.round(c.similarity_score * 100)}%</div>
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => approveSub(c.candidate_record_id)}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold"
                  >
                    <Check className="w-3.5 h-3.5" /> Approve & Replace in Cart <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
