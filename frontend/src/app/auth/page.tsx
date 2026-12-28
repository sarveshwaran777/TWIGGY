"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Check, KeyRound, ShieldCheck, Sparkles, UserPlus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["all", "veg", "nonveg", "jain", "eggetarian"] as const;
const COMMON_ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish", "fish"];

const SAFETY_POINTS = [
  "Allergen and diet rules enforced deterministically on the backend",
  "Budget caps checked before any cart change, preview, or checkout",
  "Every cart mutation and order placement needs explicit approval",
  "One profile governs web, voice, and external MCP clients",
];

export default function AuthPage() {
  const router = useRouter();
  const { profile, loginWithToken, refreshProfile, notify } = useAuth();

  const [mode, setMode] = useState<"login" | "register" | "eval">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [city, setCity] = useState(profile?.city || "Bengaluru");
  const [addressLine, setAddressLine] = useState(profile?.address_line || "Indiranagar 100ft Road");
  const [diet, setDiet] = useState<"all" | "veg" | "nonveg" | "jain" | "eggetarian">(profile?.diet || "all");
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens || []);
  const [budget, setBudget] = useState<number>(profile?.default_budget || 500);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (profile) {
      setCity(profile.city);
      setAddressLine(profile.address_line);
      setDiet(profile.diet);
      setAllergens(profile.allergens);
      setBudget(profile.default_budget);
    }
  }, [profile]);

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
        notify("Signed in cleanly. Choose your diet or food filters anytime below.", "success");
        router.push("/twiggy");
      } else if (mode === "register") {
        const res = await apiFetch<{ token: string }>("/api/auth/register", {
          method: "POST",
          body: {
            email,
            password,
            full_name: fullName,
            city,
            address_line: addressLine,
            diet: "all",
          },
          token: null,
        });
        await loginWithToken(res.token);
        notify("Account created! Pick your diet, allergens, or budget using the live filter bar.", "success");
        router.push("/twiggy");
      } else {
        const evalDiet = diet === "all" ? "veg" : diet;
        const res = await apiFetch<{ token: string }>("/api/eval/token", {
          method: "POST",
          body: { diet: evalDiet, allergens, city, budget },
          token: null,
        });
        await loginWithToken(res.token);
        notify("Evaluation sandbox token activated.", "success");
        router.push("/twiggy");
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
      <div className="mx-auto grid max-w-5xl items-start gap-8 lg:grid-cols-[0.88fr_1.12fr]">
        {/* Brand / trust panel */}
        <aside className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-ink-900 via-stone-900 to-ink-950 p-8 text-white shadow-lift">
          <div className="pointer-events-none absolute -right-20 -top-20 h-64 w-64 rounded-full bg-brand-500/30 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 -left-16 h-64 w-64 rounded-full bg-violet-600/20 blur-3xl" />
          <div className="relative">
            <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-[10.5px] font-bold uppercase tracking-[0.16em] text-brand-300">
              <ShieldCheck className="h-3.5 w-3.5" /> Safety profile
            </div>
            <h1 className="mt-5 font-display text-3xl font-semibold leading-[1.12] tracking-tight">
              Your dietary rules travel with every order.
            </h1>
            <p className="mt-3 text-[13px] leading-relaxed text-white/70">
              Sign in or create an account first. Decide your diet, allergens, and budget anytime afterward using the live filter bar across chat, restaurants, and menus.
            </p>

            <ul className="mt-7 flex flex-col gap-3">
              {SAFETY_POINTS.map((point) => (
                <li key={point} className="flex items-start gap-2.5 text-[12.5px] leading-relaxed text-white/85">
                  <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-300">
                    <Check className="h-2.5 w-2.5" strokeWidth={3} />
                  </span>
                  {point}
                </li>
              ))}
            </ul>

            <div className="mt-8 grid grid-cols-3 gap-3 border-t border-white/10 pt-5 text-center">
              {[
                ["120", "Restaurants"],
                ["3,000", "Dishes"],
                ["6", "Cities"],
              ].map(([v, l]) => (
                <div key={l}>
                  <div className="font-display text-xl font-semibold text-white">{v}</div>
                  <div className="mt-0.5 text-[10.5px] uppercase tracking-wider text-white/50">{l}</div>
                </div>
              ))}
            </div>
          </div>
        </aside>

        {/* Forms */}
        <div className="flex flex-col gap-6">
          <div>
            <div className="eyebrow">Account</div>
            <h2 className="mt-2 font-display text-3xl font-extrabold tracking-tight">Welcome to Twiggy</h2>
            <p className="page-subtitle">
              Sign in or create an account with your name, city, and address — choose diet filters after signing in.
            </p>
          </div>

          <ErrorBanner message={error} />

          {profile && (
            <form onSubmit={handleProfileUpdate} className="card-surface flex flex-col gap-4 rounded-2xl p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-brand-400 to-brand-600 text-[11px] font-bold text-white">
                    {(profile.full_name || profile.email || "U")
                      .split(" ")
                      .map((s) => s[0])
                      .slice(0, 2)
                      .join("")
                      .toUpperCase()}
                  </span>
                  <div>
                    <div className="text-sm font-semibold">{profile.full_name || "Active profile"}</div>
                    <div className="text-[11.5px] text-stone-500 dark:text-stone-400">{profile.email}</div>
                  </div>
                </div>
                {profile.is_eval_user && (
                  <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                    EVAL SANDBOX USER
                  </span>
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <label className="field-label">
                  City
                  <select value={city} onChange={(e) => setCity(e.target.value)} className="input-field">
                    {CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field-label">
                  Diet
                  <select
                    value={diet}
                    onChange={(e) => setDiet(e.target.value as typeof diet)}
                    className="input-field"
                  >
                    {DIETS.map((d) => (
                      <option key={d} value={d}>
                        {d === "all" ? "All Food (No Filter)" : d}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field-label">
                  Default budget (₹)
                  <input
                    type="number"
                    min={50}
                    max={50000}
                    value={budget}
                    onChange={(e) => setBudget(Number(e.target.value))}
                    className="input-field"
                  />
                </label>
              </div>

              <label className="field-label">
                Delivery address
                <input
                  type="text"
                  value={addressLine}
                  onChange={(e) => setAddressLine(e.target.value)}
                  className="input-field"
                />
              </label>

              <div>
                <div className="field-label">Allergens (strict exclusion)</div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {COMMON_ALLERGENS.map((alg) => {
                    const selected = allergens.includes(alg);
                    return (
                      <button
                        type="button"
                        key={alg}
                        onClick={() => toggleAllergen(alg)}
                        className={`rounded-full border px-3 py-1 text-[11.5px] font-semibold transition ${
                          selected
                            ? "border-rose-600 bg-rose-600 text-white shadow-sm"
                            : "border-stone-200 text-stone-600 hover:border-rose-300 hover:text-rose-600 dark:border-stone-700 dark:text-stone-300"
                        }`}
                      >
                        {alg.replace("_", " ")}
                      </button>
                    );
                  })}
                </div>
              </div>

              <button type="submit" disabled={busy} className="btn-primary self-start">
                {busy ? "Saving..." : "Save profile changes"}
              </button>
            </form>
          )}

          <div className="card-surface rounded-2xl p-6">
            <div className="inline-flex w-full flex-wrap gap-1 rounded-xl bg-stone-100 p-1 dark:bg-stone-800/70">
              {[
                { id: "login", label: "Sign In", icon: KeyRound },
                { id: "register", label: "Create Account", icon: UserPlus },
                { id: "eval", label: "Eval Token", icon: Sparkles },
              ].map((tab) => {
                const Icon = tab.icon;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setMode(tab.id as typeof mode)}
                    className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition ${
                      mode === tab.id
                        ? "bg-white text-stone-900 shadow-sm dark:bg-stone-900 dark:text-white"
                        : "text-stone-500 hover:text-stone-800 dark:text-stone-400 dark:hover:text-stone-200"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" /> {tab.label}
                  </button>
                );
              })}
            </div>

            <form onSubmit={handleAuthSubmit} className="mt-5 flex flex-col gap-4">
              {mode !== "eval" && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="field-label">
                    Email
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="input-field"
                    />
                  </label>
                  <label className="field-label">
                    Password
                    <input
                      type="password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Minimum 6 characters"
                      className="input-field"
                    />
                  </label>
                </div>
              )}

              {mode === "register" && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="field-label">
                    Full name
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Aarav Sharma"
                      className="input-field"
                    />
                  </label>
                  <label className="field-label">
                    City
                    <select value={city} onChange={(e) => setCity(e.target.value)} className="input-field">
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field-label sm:col-span-2">
                    Delivery address
                    <input
                      type="text"
                      value={addressLine}
                      onChange={(e) => setAddressLine(e.target.value)}
                      placeholder="Indiranagar 100ft Road"
                      className="input-field"
                    />
                  </label>
                </div>
              )}

              {mode === "eval" && (
                <>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <label className="field-label">
                      City
                      <select value={city} onChange={(e) => setCity(e.target.value)} className="input-field">
                        {CITIES.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-label">
                      Diet
                      <select
                        value={diet}
                        onChange={(e) => setDiet(e.target.value as typeof diet)}
                        className="input-field"
                      >
                        {DIETS.map((d) => (
                          <option key={d} value={d}>
                            {d}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-label">
                      Default budget (₹)
                      <input
                        type="number"
                        min={50}
                        max={50000}
                        value={budget}
                        onChange={(e) => setBudget(Number(e.target.value))}
                        className="input-field"
                      />
                    </label>
                  </div>

                  <div>
                    <div className="field-label">Allergens</div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {COMMON_ALLERGENS.map((alg) => (
                        <button
                          type="button"
                          key={alg}
                          onClick={() => toggleAllergen(alg)}
                          className={`rounded-full border px-3 py-1 text-[11.5px] font-semibold transition ${
                            allergens.includes(alg)
                              ? "border-rose-600 bg-rose-600 text-white shadow-sm"
                              : "border-stone-200 text-stone-600 hover:border-rose-300 hover:text-rose-600 dark:border-stone-700 dark:text-stone-300"
                          }`}
                        >
                          {alg.replace("_", " ")}
                        </button>
                      ))}
                    </div>
                  </div>
                </>
              )}

              {mode === "eval" && (
                <div className="rounded-xl border border-brand-200/70 bg-brand-50/60 px-3.5 py-3 text-[12px] leading-relaxed text-brand-900 dark:border-brand-900/60 dark:bg-brand-950/30 dark:text-brand-200">
                  Generates an isolated sandbox user with the diet, allergen, city, and budget preferences selected here.
                  Nothing is shared with other users.
                </div>
              )}

              <button type="submit" disabled={busy} className="btn-primary w-full py-3 text-sm">
                {busy
                  ? "Connecting to backend (may take ~30s if waking)..."
                  : mode === "login"
                  ? "Sign In"
                  : mode === "register"
                  ? "Create Account & Continue"
                  : "Generate Evaluation Token"}
              </button>
            </form>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
