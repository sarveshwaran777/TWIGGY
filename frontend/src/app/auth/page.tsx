"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { KeyRound, ShieldCheck, Sparkles, UserPlus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["veg", "nonveg", "jain", "eggetarian"] as const;
const COMMON_ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish", "fish"];

export default function AuthPage() {
  const router = useRouter();
  const { profile, loginWithToken, refreshProfile, notify } = useAuth();

  const [mode, setMode] = useState<"login" | "register" | "eval">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [city, setCity] = useState(profile?.city || "Bengaluru");
  const [addressLine, setAddressLine] = useState(profile?.address_line || "Indiranagar 100ft Road");
  const [diet, setDiet] = useState<"veg" | "nonveg" | "jain" | "eggetarian">(profile?.diet || "veg");
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens || []);
  const [budget, setBudget] = useState<number>(profile?.default_budget || 500);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function toggleAllergen(alg: string) {
    setAllergens((prev) => (prev.includes(alg) ? prev.filter((a) => a !== alg) : [...prev, alg]));
  }

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "login") {
        const res = await apiFetch<{ token: string }>("/api/auth/login", {
          method: "POST",
          body: { email, password },
          token: null,
        });
        await loginWithToken(res.token);
        notify("Signed in successfully.", "success");
        router.push("/genie");
      } else if (mode === "register") {
        const res = await apiFetch<{ token: string }>("/api/auth/register", {
          method: "POST",
          body: {
            email,
            password,
            full_name: fullName,
            city,
            address_line: addressLine,
            diet,
            allergens,
            default_budget: budget,
          },
          token: null,
        });
        await loginWithToken(res.token);
        notify("Account created and signed in.", "success");
        router.push("/genie");
      } else {
        const res = await apiFetch<{ token: string }>("/api/eval/token", {
          method: "POST",
          body: { diet, allergens, city, budget },
          token: null,
        });
        await loginWithToken(res.token);
        notify("Evaluation sandbox token activated.", "success");
        router.push("/genie");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleProfileUpdate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await apiFetch("/api/profile", {
        method: "PATCH",
        body: {
          city,
          address_line: addressLine,
          diet,
          allergens,
          default_budget: budget,
        },
      });
      await refreshProfile();
      notify("Profile preferences updated.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell showRightCart={false}>
      <div className="max-w-3xl mx-auto flex flex-col gap-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Authentication & Dietary Safety Profile</h1>
          <p className="text-sm text-stone-500 dark:text-stone-400 mt-1">
            Your dietary rules and allergens are enforced deterministically on the backend across Genie and MCP clients.
          </p>
        </div>

        <ErrorBanner message={error} />

        {profile && (
          <form onSubmit={handleProfileUpdate} className="card-surface rounded-2xl p-6 flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-semibold text-sm">
                <ShieldCheck className="w-4 h-4 text-brand-500" />
                Active Profile ({profile.email})
              </div>
              {profile.is_eval_user && (
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-amber-100 text-amber-800">
                  EVAL SANDBOX USER
                </span>
              )}
            </div>

            <div className="grid sm:grid-cols-3 gap-4">
              <label className="text-xs font-medium flex flex-col gap-1">
                City
                <select
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </label>
              <label className="text-xs font-medium flex flex-col gap-1">
                Diet
                <select
                  value={diet}
                  onChange={(e) => setDiet(e.target.value as typeof diet)}
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                >
                  {DIETS.map((d) => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </select>
              </label>
              <label className="text-xs font-medium flex flex-col gap-1">
                Default Budget (₹)
                <input
                  type="number"
                  min={50}
                  max={50000}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                />
              </label>
            </div>

            <label className="text-xs font-medium flex flex-col gap-1">
              Delivery Address
              <input
                type="text"
                value={addressLine}
                onChange={(e) => setAddressLine(e.target.value)}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
              />
            </label>

            <div className="text-xs font-medium">
              Allergens (Strict Exclusion)
              <div className="flex flex-wrap gap-2 mt-2">
                {COMMON_ALLERGENS.map((alg) => {
                  const selected = allergens.includes(alg);
                  return (
                    <button
                      type="button"
                      key={alg}
                      onClick={() => toggleAllergen(alg)}
                      className={`px-3 py-1 rounded-full text-xs font-semibold border transition ${
                        selected
                          ? "bg-rose-600 text-white border-rose-600"
                          : "border-stone-300 dark:border-stone-700 hover:border-brand-400"
                      }`}
                    >
                      {alg}
                    </button>
                  );
                })}
              </div>
            </div>

            <button
              type="submit"
              disabled={busy}
              className="self-start px-5 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold transition"
            >
              {busy ? "Saving..." : "Save Profile Changes"}
            </button>
          </form>
        )}

        <div className="card-surface rounded-2xl p-6 flex flex-col gap-5">
          <div className="flex flex-wrap gap-2 border-b border-stone-200 dark:border-stone-800 pb-3">
            {[
              { id: "login", label: "Sign In", icon: KeyRound },
              { id: "register", label: "Create Account", icon: UserPlus },
              { id: "eval", label: "Quick Eval Token (Testing)", icon: Sparkles },
            ].map((tab) => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setMode(tab.id as typeof mode)}
                  className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold transition ${
                    mode === tab.id
                      ? "bg-brand-500 text-white"
                      : "subtle-surface hover:border-brand-300"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" /> {tab.label}
                </button>
              );
            })}
          </div>

          <form onSubmit={handleAuthSubmit} className="flex flex-col gap-4">
            {mode !== "eval" && (
              <div className="grid sm:grid-cols-2 gap-4">
                <label className="text-xs font-medium flex flex-col gap-1">
                  Email
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                  />
                </label>
                <label className="text-xs font-medium flex flex-col gap-1">
                  Password
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Minimum 6 characters"
                    className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                  />
                </label>
              </div>
            )}

            {mode === "register" && (
              <label className="text-xs font-medium flex flex-col gap-1">
                Full Name
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Aarav Sharma"
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                />
              </label>
            )}

            {mode !== "login" && (
              <>
                <div className="grid sm:grid-cols-3 gap-4">
                  <label className="text-xs font-medium flex flex-col gap-1">
                    City
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                  <label className="text-xs font-medium flex flex-col gap-1">
                    Diet
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value as typeof diet)}
                      className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                    >
                      {DIETS.map((d) => (
                        <option key={d} value={d}>{d}</option>
                      ))}
                    </select>
                  </label>
                  <label className="text-xs font-medium flex flex-col gap-1">
                    Default Budget (₹)
                    <input
                      type="number"
                      min={50}
                      max={50000}
                      value={budget}
                      onChange={(e) => setBudget(Number(e.target.value))}
                      className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                    />
                  </label>
                </div>

                <div className="text-xs font-medium">
                  Allergens
                  <div className="flex flex-wrap gap-2 mt-2">
                    {COMMON_ALLERGENS.map((alg) => (
                      <button
                        type="button"
                        key={alg}
                        onClick={() => toggleAllergen(alg)}
                        className={`px-3 py-1 rounded-full text-xs font-semibold border transition ${
                          allergens.includes(alg)
                            ? "bg-rose-600 text-white border-rose-600"
                            : "border-stone-300 dark:border-stone-700"
                        }`}
                      >
                        {alg}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={busy}
              className="px-5 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-60 text-white text-sm font-semibold transition"
            >
              {busy
                ? "Connecting to backend (may take ~30s if waking)..."
                : mode === "login"
                ? "Sign In"
                : mode === "register"
                ? "Create Account & Continue"
                : "Generate Evaluation Token (/api/eval/token)"}
            </button>
          </form>
        </div>
      </div>
    </AppShell>
  );
}
