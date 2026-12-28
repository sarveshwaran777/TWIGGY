"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CheckCircle2, MapPin, ShieldCheck, SlidersHorizontal, Sparkles } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = [
  { value: "all", label: "All Food (No Filter)" },
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain Strict" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Vegetarian" },
] as const;
const COMMON_ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "sesame", "shellfish", "egg", "mustard"];

export default function OnboardingPage() {
  const router = useRouter();
  const { token, profile, refreshProfile, notify } = useAuth();

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [city, setCity] = useState(profile?.city || "Bengaluru");
  const [addressLine, setAddressLine] = useState(profile?.address_line || "Indiranagar 100ft Road");
  const [addressValid, setAddressValid] = useState<{ eligible: boolean; reason: string } | null>(null);

  const [diet, setDiet] = useState<"all" | "veg" | "nonveg" | "jain" | "eggetarian">(profile?.diet || "all");
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens || []);
  const [budget, setBudget] = useState<number>(profile?.default_budget || 500);
  const [spice, setSpice] = useState<number>(profile?.spice_tolerance ?? 3);
  const [memoryEnabled, setMemoryEnabled] = useState<boolean>(profile?.memory_enabled ?? true);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (profile) {
      setCity(profile.city);
      setAddressLine(profile.address_line);
      setDiet(profile.diet);
      setAllergens(profile.allergens);
      setBudget(profile.default_budget);
      setSpice(profile.spice_tolerance);
      setMemoryEnabled(profile.memory_enabled);
    }
  }, [profile]);

  function toggleAllergen(item: string) {
    setAllergens((prev) => (prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]));
  }

  async function validateAddress() {
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch<{ valid: boolean; eligible: boolean; normalized_city: string; reason: string }>(
        "/api/v1/delivery/validate-address",
        { method: "POST", body: { city, address_line: addressLine } }
      );
      setAddressValid({ eligible: res.eligible, reason: res.reason });
      if (res.eligible) {
        notify("Delivery address validated cleanly.", "success");
      } else {
        notify(res.reason, "error");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Address validation failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveOnboarding() {
    setError(null);
    setBusy(true);
    try {
      await apiFetch("/api/v1/profile", {
        method: "PATCH",
        body: {
          city,
          address_line: addressLine,
          diet,
          allergens,
          default_budget: budget,
          spice_tolerance: spice,
          memory_enabled: memoryEnabled,
        },
      });
      await refreshProfile();
      notify("Onboarding preferences saved and active across Genie & MCP.", "success");
      router.push("/twiggy");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save profile settings");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell showRightCart={false}>
      <div className="max-w-2xl mx-auto flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <SlidersHorizontal className="w-6 h-6 text-brand-500" />
            Genie Safety & Commerce Onboarding
          </h1>
          <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
            Configure verified delivery eligibility, hard allergen & diet guardrails, and preference memory consent in 3 steps.
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState
            title="Create or unlock your session first"
            description="Sign in, register, or mint an isolated evaluation bearer token before configuring onboarding constraints."
            action={
              <Link href="/auth" className="px-4 py-2 rounded-xl bg-brand-500 text-white text-xs font-semibold">
                Go to Authentication
              </Link>
            }
          />
        ) : (
          <div className="card-surface rounded-2xl p-6 flex flex-col gap-5">
            <div className="grid grid-cols-3 gap-2 text-xs font-semibold">
              {[
                { n: 1, title: "1. Location" },
                { n: 2, title: "2. Safety & Diet" },
                { n: 3, title: "3. Budget & Consent" },
              ].map((s) => (
                <button
                  key={s.n}
                  type="button"
                  onClick={() => setStep(s.n as 1 | 2 | 3)}
                  className={`py-2 px-3 rounded-xl border text-center transition ${
                    step === s.n
                      ? "bg-brand-50 border-brand-400 text-brand-700 dark:bg-brand-950/50 dark:text-brand-300"
                      : "subtle-surface text-stone-500"
                  }`}
                >
                  {s.title}
                </button>
              ))}
            </div>

            {step === 1 && (
              <div className="flex flex-col gap-4 text-xs">
                <div className="flex items-center gap-2 font-bold text-sm">
                  <MapPin className="w-4 h-4 text-brand-500" /> Delivery City & Address Eligibility
                </div>
                <label className="flex flex-col gap-1 font-medium">
                  Supported City
                  <select
                    value={city}
                    onChange={(e) => {
                      setCity(e.target.value);
                      setAddressValid(null);
                    }}
                    className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                  >
                    {CITIES.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1 font-medium">
                  Street / Locality Address
                  <input
                    type="text"
                    value={addressLine}
                    onChange={(e) => {
                      setAddressLine(e.target.value);
                      setAddressValid(null);
                    }}
                    className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                  />
                </label>
                {addressValid && (
                  <div
                    className={`rounded-xl p-3 border text-xs ${
                      addressValid.eligible
                        ? "bg-emerald-50 border-emerald-200 text-emerald-800 dark:bg-emerald-950/40 dark:border-emerald-800 dark:text-emerald-200"
                        : "bg-red-50 border-red-200 text-red-800 dark:bg-red-950/40 dark:border-red-800 dark:text-red-200"
                    }`}
                  >
                    {addressValid.reason}
                  </div>
                )}
                <div className="flex items-center justify-between pt-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={validateAddress}
                    className="px-4 py-2 rounded-xl border border-stone-300 dark:border-stone-700 font-semibold hover:bg-stone-100 dark:hover:bg-stone-800"
                  >
                    {busy ? "Checking..." : "Validate Address Eligibility"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setStep(2)}
                    className="px-5 py-2 rounded-xl bg-brand-500 text-white font-semibold"
                  >
                    Continue to Safety
                  </button>
                </div>
              </div>
            )}

            {step === 2 && (
              <div className="flex flex-col gap-4 text-xs">
                <div className="flex items-center gap-2 font-bold text-sm">
                  <ShieldCheck className="w-4 h-4 text-brand-500" /> Deterministic Diet & Allergen Guardrails
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                  {DIETS.map((d) => (
                    <button
                      key={d.value}
                      type="button"
                      onClick={() => setDiet(d.value)}
                      className={`p-3 rounded-xl border font-semibold text-left ${
                        diet === d.value
                          ? "bg-brand-50 border-brand-500 text-brand-700 dark:bg-brand-950/50 dark:text-brand-300"
                          : "subtle-surface"
                      }`}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
                <div>
                  <div className="font-medium mb-2">Hard Allergen Exclusions (Allergy Shield enforces fail-closed blocking)</div>
                  <div className="flex flex-wrap gap-2">
                    {COMMON_ALLERGENS.map((a) => {
                      const active = allergens.includes(a);
                      return (
                        <button
                          key={a}
                          type="button"
                          onClick={() => toggleAllergen(a)}
                          className={`px-3 py-1.5 rounded-full border font-semibold capitalize ${
                            active
                              ? "bg-red-100 border-red-400 text-red-800 dark:bg-red-950 dark:text-red-200"
                              : "subtle-surface text-stone-600 dark:text-stone-300"
                          }`}
                        >
                          {active ? `Blocked: ${a}` : a.replace("_", " ")}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="flex items-center justify-between pt-2">
                  <button type="button" onClick={() => setStep(1)} className="px-4 py-2 rounded-xl border border-stone-300 dark:border-stone-700 font-semibold">
                    Back
                  </button>
                  <button type="button" onClick={() => setStep(3)} className="px-5 py-2 rounded-xl bg-brand-500 text-white font-semibold">
                    Continue to Preferences
                  </button>
                </div>
              </div>
            )}

            {step === 3 && (
              <div className="flex flex-col gap-4 text-xs">
                <div className="flex items-center gap-2 font-bold text-sm">
                  <Sparkles className="w-4 h-4 text-brand-500" /> Default Budget, Spice & Personalization Consent
                </div>
                <div className="grid sm:grid-cols-2 gap-4">
                  <label className="flex flex-col gap-1 font-medium">
                    Default Meal Budget (₹)
                    <input
                      type="number"
                      min={50}
                      max={50000}
                      value={budget}
                      onChange={(e) => setBudget(Number(e.target.value))}
                      className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-sm"
                    />
                  </label>
                  <label className="flex flex-col gap-1 font-medium">
                    Spice Tolerance ({spice}/5)
                    <input
                      type="range"
                      min={0}
                      max={5}
                      value={spice}
                      onChange={(e) => setSpice(Number(e.target.value))}
                      className="mt-2 accent-orange-500"
                    />
                  </label>
                </div>
                <label className="subtle-surface rounded-xl p-3 flex items-start gap-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={memoryEnabled}
                    onChange={(e) => setMemoryEnabled(e.target.checked)}
                    className="mt-0.5"
                  />
                  <span>
                    <strong>Enable Predictive Preference Memory:</strong> Remember favorite cuisines & budget signals with consent. Sensitive attributes remain permanently blocked.
                  </span>
                </label>
                <div className="flex items-center justify-between pt-2">
                  <button type="button" onClick={() => setStep(2)} className="px-4 py-2 rounded-xl border border-stone-300 dark:border-stone-700 font-semibold">
                    Back
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={saveOnboarding}
                    className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    {busy ? "Saving..." : "Save Profile & Launch Genie"}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
