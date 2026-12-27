"use client";

import React, { useEffect, useState } from "react";
import { Shield } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface SafetyEval {
  dish_id: string;
  dish_name: string;
  status: string;
  diet_status: string;
  declared_allergen_status: string;
  cross_contamination_status: string;
  reason: string;
  evidence: Array<{ source: string; signal_type: string; detail: string }>;
  timestamp: string;
}

export default function SafetyCenterPage() {
  const { token, profile } = useAuth();
  const [dishId, setDishId] = useState("D0352");
  const [evalRes, setEvalRes] = useState<SafetyEval | null>(null);
  const [history, setHistory] = useState<Array<Record<string, unknown>>>([]);
  const [error, setError] = useState<string | null>(null);

  async function loadHistory() {
    if (!token) return;
    try {
      const h = await apiFetch<Array<Record<string, unknown>>>("/api/safety/history");
      setHistory(h);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    loadHistory();
  }, [token]);

  async function inspectDish(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiFetch<{ primary: SafetyEval }>("/api/safety/evaluate", {
        method: "POST",
        body: { dish_id: dishId, persist_audit: true },
      });
      setEvalRes(res.primary);
      await loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Safety evaluation failed");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Shield className="w-6 h-6 text-brand-500" />
            Genie Allergy Safety Center
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Deterministic 3-state verification (PASS / BLOCKED / UNKNOWN). Missing allergen data is never treated as proof of safety.
          </p>
        </div>

        <ErrorBanner message={error} />

        {profile && (
          <div className="subtle-surface rounded-2xl p-4 text-xs flex flex-wrap gap-6">
            <div>Active Diet: <strong className="uppercase">{profile.diet}</strong></div>
            <div>Strict Allergens: <strong>{profile.allergens.length ? profile.allergens.join(", ") : "None"}</strong></div>
            <div>Cross-Contamination Policy: <strong>Never claimed safe without certificate</strong></div>
          </div>
        )}

        <form onSubmit={inspectDish} className="card-surface rounded-2xl p-4 flex flex-wrap gap-3 text-xs">
          <input
            value={dishId}
            onChange={(e) => setDishId(e.target.value)}
            placeholder="Dish ID (e.g. D0352 Fish Fry, D0010 Lemon Rice, D0001 Dosa)"
            className="flex-1 rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
          />
          <button
            type="submit"
            disabled={!token}
            className="px-4 py-2 rounded-xl bg-brand-500 text-white font-semibold"
          >
            Evaluate with Allergy Shield
          </button>
        </form>

        {evalRes && (
          <div className="card-surface rounded-2xl p-5 flex flex-col gap-3 text-xs">
            <div className="flex items-center justify-between">
              <div className="font-bold text-base">{evalRes.dish_name} ({evalRes.dish_id})</div>
              <SafetyBadge status={evalRes.status} />
            </div>
            <div className="grid sm:grid-cols-3 gap-2">
              <div className="subtle-surface rounded-xl p-2.5">Diet Check: <strong>{evalRes.diet_status}</strong></div>
              <div className="subtle-surface rounded-xl p-2.5">Declared/Inferred Allergen: <strong>{evalRes.declared_allergen_status}</strong></div>
              <div className="subtle-surface rounded-xl p-2.5">Cross-Contamination: <strong>{evalRes.cross_contamination_status}</strong></div>
            </div>
            <p className="text-sm">{evalRes.reason}</p>
            <div className="border-t border-stone-200 dark:border-stone-800 pt-2">
              <div className="font-bold mb-1">Deterministic Evidence Signals</div>
              {evalRes.evidence.map((ev, i) => (
                <div key={i} className="text-[11px] text-stone-500">
                  • <code>{ev.source}</code> ({ev.signal_type}): {ev.detail}
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="card-surface rounded-2xl p-5">
          <h2 className="font-bold text-sm mb-3">Safety Audit Trail ({history.length})</h2>
          <div className="flex flex-col gap-2 text-xs">
            {history.slice(0, 15).map((row) => (
              <div key={String(row.id)} className="border-b last:border-0 border-stone-100 dark:border-stone-800 pb-2 flex items-center justify-between gap-3">
                <div>
                  <span className="font-mono font-semibold">{String(row.dish_id)}</span> — {String(row.reason)}
                </div>
                <SafetyBadge status={String(row.status)} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
