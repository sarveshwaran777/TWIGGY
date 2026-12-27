"use client";

import React, { useEffect, useState } from "react";
import { HeartHandshake, Plus, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface PreferenceData {
  memory_enabled: boolean;
  preferences: Array<{
    id: string;
    preference_type: string;
    preference_key: string;
    confidence: number;
    source: string;
    updated_at: string;
  }>;
  recent_events: Array<{ id: string; event_type: string; created_at: string }>;
}

export default function PreferencesPage() {
  const { token, notify } = useAuth();
  const [data, setData] = useState<PreferenceData | null>(null);
  const [keyInput, setKeyInput] = useState("South Indian");
  const [typeInput, setTypeInput] = useState("cuisine");
  const [error, setError] = useState<string | null>(null);

  async function load() {
    if (!token) return;
    try {
      const res = await apiFetch<PreferenceData>("/api/preferences");
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load preferences");
    }
  }

  useEffect(() => {
    load();
  }, [token]);

  async function toggleMemory(enabled: boolean) {
    try {
      const res = await apiFetch<PreferenceData>("/api/preferences", {
        method: "PATCH",
        body: { memory_enabled: enabled },
      });
      setData(res);
      notify(`Preference memory ${enabled ? "enabled" : "disabled"}.`, "info");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to toggle memory");
    }
  }

  async function addPref(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await apiFetch<PreferenceData>("/api/preferences", {
        method: "PATCH",
        body: {
          upsert_item: {
            preference_type: typeInput,
            preference_key: keyInput,
            preference_value: { explicit: true },
            confidence: 0.9,
            source: "explicit",
          },
        },
      });
      setData(res);
      notify("Saved preference record.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  }

  async function deletePref(id: string) {
    try {
      const res = await apiFetch<PreferenceData>("/api/preferences", {
        method: "PATCH",
        body: { delete_preference_id: id },
      });
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed");
    }
  }

  async function clearAll() {
    try {
      const res = await apiFetch<PreferenceData>("/api/preferences", {
        method: "PATCH",
        body: { clear_all: true },
      });
      setData(res);
      notify("Cleared all learned preferences.", "info");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Clear failed");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <HeartHandshake className="w-6 h-6 text-brand-500" />
            Predictive Preference Memory
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Consent-governed memory with confidence scores. Explicit instructions always override historical preferences.
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState title="Sign in required" description="Manage your consent-aware food preference memory." />
        ) : data && (
          <>
            <div className="card-surface rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
              <div className="text-xs">
                <div className="font-bold text-sm">Preference Learning Consent</div>
                <div className="text-stone-500 mt-0.5">
                  Status: <strong>{data.memory_enabled ? "Active (learning from confirmed orders)" : "Disabled"}</strong>
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => toggleMemory(!data.memory_enabled)}
                  className={`px-4 py-2 rounded-xl text-xs font-semibold ${
                    data.memory_enabled ? "subtle-surface" : "bg-brand-500 text-white"
                  }`}
                >
                  {data.memory_enabled ? "Disable Memory" : "Enable Memory"}
                </button>
                <button
                  type="button"
                  onClick={clearAll}
                  className="px-4 py-2 rounded-xl border border-red-300 text-red-600 text-xs font-semibold"
                >
                  Delete All Records
                </button>
              </div>
            </div>

            <form onSubmit={addPref} className="card-surface rounded-2xl p-4 flex flex-wrap gap-3 text-xs">
              <select
                value={typeInput}
                onChange={(e) => setTypeInput(e.target.value)}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              >
                <option value="cuisine">cuisine</option>
                <option value="favorite_dish">favorite_dish</option>
                <option value="rejected_dish">rejected_dish</option>
              </select>
              <input
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder="e.g. South Indian, D0001"
                className="flex-1 rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
              <button type="submit" className="inline-flex items-center gap-1 px-4 py-2 rounded-xl bg-brand-500 text-white font-semibold">
                <Plus className="w-3.5 h-3.5" /> Add Preference
              </button>
            </form>

            <div className="grid sm:grid-cols-2 gap-3">
              {data.preferences.map((p) => (
                <div key={p.id} className="card-surface rounded-2xl p-4 flex items-center justify-between gap-3 text-xs">
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-brand-100 text-brand-800 text-[10px] font-bold uppercase">
                        {p.preference_type}
                      </span>
                      <span className="font-bold text-sm">{p.preference_key}</span>
                    </div>
                    <div className="mt-2 w-full bg-stone-200 dark:bg-stone-800 h-1.5 rounded-full overflow-hidden">
                      <div className="bg-brand-500 h-full" style={{ width: `${Math.round(p.confidence * 100)}%` }} />
                    </div>
                    <div className="text-[11px] text-stone-500 mt-1">
                      Confidence: {Math.round(p.confidence * 100)}% · Source: {p.source}
                    </div>
                  </div>
                  <button type="button" onClick={() => deletePref(p.id)} className="text-stone-400 hover:text-red-500">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
