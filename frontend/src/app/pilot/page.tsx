"use client";

import React, { useEffect, useState } from "react";
import {
  BadgeCheck,
  BarChart3,
  CheckCircle2,
  ClipboardCheck,
  FileSpreadsheet,
  IndianRupee,
  Power,
  ShieldAlert,
  Store,
  Utensils,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface PilotMerchant {
  id: string;
  name: string;
  legal_entity_name: string;
  fssai_license: string;
  city: string;
  cuisine: string;
  address_line: string;
  open_hours: string;
  is_open: boolean;
  merchant_classification: string;
  verification_status: string;
  is_commercial_verified: boolean;
  verification_notes?: string | null;
}

interface PilotDish {
  id: string;
  merchant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  price: number;
  previous_price?: number | null;
  prep_minutes: number;
  is_available: boolean;
  ingredients: string[];
  allergens: string[];
  shared_equipment_risks: string[];
  kitchen_certified: boolean;
  certificate_ref?: string | null;
  declaration_verified: boolean;
  safety_status: string;
  cross_contamination_status: string;
  safety_reason: string;
}

interface PilotOrder {
  id: string;
  merchant_id: string;
  status: string;
  total_amount: number;
  safety_status: string;
  cross_contamination_status: string;
  delivery_address: string;
  items_snapshot: Array<{ dish_name: string; quantity: number; line_total: number }>;
  created_at: string;
}

interface PilotAnalytics {
  merchant_id: string;
  verification_status: string;
  is_commercial_verified: boolean;
  menu_metrics: {
    total_dishes: number;
    available_dishes: number;
    ingredient_declared_count: number;
    ingredient_coverage_percent: number;
    cross_contamination_certified_count: number;
    price_updates_recorded: number;
  };
  order_metrics: {
    total_orders: number;
    accepted_or_progressed: number;
    delivered_orders: number;
    rejected_orders: number;
    gross_revenue_inr: number;
    acceptance_rate_percent: number;
    top_dishes: Array<{ name: string; units_sold: number }>;
  };
}

export default function PilotMerchantConsolePage() {
  const { token, profile } = useAuth();
  const [merchants, setMerchants] = useState<PilotMerchant[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [dishes, setDishes] = useState<PilotDish[]>([]);
  const [orders, setOrders] = useState<PilotOrder[]>([]);
  const [analytics, setAnalytics] = useState<PilotAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Registration form state
  const [name, setName] = useState("");
  const [legalName, setLegalName] = useState("");
  const [fssai, setFssai] = useState("11223344556677");
  const [phone, setPhone] = useState("+91-9800000001");
  const [city, setCity] = useState("Bengaluru");
  const [cuisine, setCuisine] = useState("South Indian");
  const [address, setAddress] = useState("Koramangala 4th Block");

  // CSV menu import state
  const [csvText, setCsvText] = useState(
    "name,veg_type,jain_friendly,spice_level,price,prep_minutes,ingredients,allergens\n" +
      "Millet Idli Platter,veg,true,1,160,18,rice|urad dal|millet,\n" +
      "Peanut Chutney Bowl,veg,true,2,90,10,roasted peanuts|coconut,peanut"
  );

  async function loadMerchants(pickId?: string) {
    if (!token) return;
    try {
      const list = await apiFetch<PilotMerchant[]>("/api/v1/pilot/merchants");
      setMerchants(list);
      const nextId = pickId || selectedId || (list[0]?.id ?? "");
      if (nextId) {
        setSelectedId(nextId);
        await loadMerchantWorkspace(nextId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load pilot merchants");
    }
  }

  async function loadMerchantWorkspace(merchantId: string) {
    if (!token || !merchantId) return;
    try {
      const menu = await apiFetch<PilotDish[]>(`/api/v1/pilot/merchants/${merchantId}/menu`);
      setDishes(menu);
    } catch {
      setDishes([]);
    }
    try {
      const [ord, anl] = await Promise.all([
        apiFetch<PilotOrder[]>(`/api/v1/pilot/merchants/${merchantId}/orders`),
        apiFetch<PilotAnalytics>(`/api/v1/pilot/merchants/${merchantId}/analytics`),
      ]);
      setOrders(ord);
      setAnalytics(anl);
    } catch {
      setOrders([]);
      setAnalytics(null);
    }
  }

  useEffect(() => {
    loadMerchants();
  }, [token]);

  async function registerMerchant(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    try {
      const created = await apiFetch<PilotMerchant>("/api/v1/pilot/merchants", {
        method: "POST",
        body: {
          name,
          legal_entity_name: legalName || `${name} Hospitality LLP`,
          fssai_license: fssai,
          contact_phone: phone,
          city,
          cuisine,
          address_line: address,
        },
      });
      setStatusMsg(`Registered applicant ${created.id} (${created.verification_status}).`);
      setName("");
      await loadMerchants(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    }
  }

  async function handleVerify(verification_status: string) {
    if (!selectedId) return;
    setError(null);
    setStatusMsg(null);
    try {
      const res = await apiFetch<PilotMerchant>(`/api/v1/pilot/merchants/${selectedId}/verify`, {
        method: "POST",
        body: {
          verification_status,
          verification_notes: `Reviewed commercial compliance via Pilot Console (${verification_status}).`,
        },
      });
      setStatusMsg(`Merchant ${res.id} updated to ${res.verification_status}.`);
      await loadMerchants(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification requires Admin role");
    }
  }

  async function handleImportCsv(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedId) return;
    setError(null);
    setStatusMsg(null);
    try {
      const res = await apiFetch<{ imported_count: number }>(`/api/v1/pilot/merchants/${selectedId}/menu/import`, {
        method: "POST",
        body: { csv_text: csvText },
      });
      setStatusMsg(`Imported ${res.imported_count} pilot dish(es) with explicit declarations.`);
      await loadMerchantWorkspace(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Menu import failed");
    }
  }

  async function toggleMerchantOpen(m: PilotMerchant) {
    setError(null);
    try {
      await apiFetch(`/api/v1/pilot/merchants/${m.id}/availability`, {
        method: "PATCH",
        body: { is_open: !m.is_open },
      });
      await loadMerchants(m.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed updating availability");
    }
  }

  async function bumpDishPrice(d: PilotDish, delta: number) {
    setError(null);
    try {
      await apiFetch(`/api/v1/pilot/merchants/${d.merchant_id}/dishes/${d.id}`, {
        method: "PATCH",
        body: { price: Math.max(10, d.price + delta) },
      });
      await loadMerchantWorkspace(d.merchant_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Price update failed");
    }
  }

  async function toggleDishAvail(d: PilotDish) {
    setError(null);
    try {
      await apiFetch(`/api/v1/pilot/merchants/${d.merchant_id}/dishes/${d.id}`, {
        method: "PATCH",
        body: { is_available: !d.is_available },
      });
      await loadMerchantWorkspace(d.merchant_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dish availability toggle failed");
    }
  }

  async function orderDecision(orderId: string, decision: "ACCEPT" | "REJECT") {
    if (!selectedId) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/pilot/merchants/${selectedId}/orders/${orderId}/decision`, {
        method: "POST",
        body: { decision, reason: decision === "ACCEPT" ? "Kitchen confirmed preparation" : "Kitchen capacity full" },
      });
      await loadMerchantWorkspace(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order decision failed");
    }
  }

  async function advanceOrder(orderId: string, to_status: "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED") {
    if (!selectedId) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/pilot/merchants/${selectedId}/orders/${orderId}/status`, {
        method: "POST",
        body: { to_status },
      });
      await loadMerchantWorkspace(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status advance failed");
    }
  }

  const activeMerchant = merchants.find((m) => m.id === selectedId) || null;

  return (
    <AppShell showRightCart={false}>
      <div className="flex flex-col gap-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
              <Store className="w-6 h-6 text-brand-500" />
              Commercial Restaurant Pilot Console
            </h1>
            <p className="text-xs text-stone-500 mt-1">
              Merchant registration, FSSAI verification, menu &amp; allergen declaration import, live pricing/availability, order acceptance, and operational analytics.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/50 dark:text-amber-200 dark:border-amber-800">
            <ShieldAlert className="w-3.5 h-3.5" />
            120 Synthetic Dataset Restaurants (R001–R120) remain UNVERIFIED evaluation fixtures
          </span>
        </div>

        <ErrorBanner message={error} />
        {statusMsg && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 dark:bg-emerald-950/40 dark:border-emerald-900 dark:text-emerald-200 px-4 py-2.5 text-xs flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            {statusMsg}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Registration Card */}
          <form onSubmit={registerMerchant} className="card-surface rounded-2xl p-5 flex flex-col gap-3">
            <h2 className="text-sm font-bold flex items-center gap-2">
              <ClipboardCheck className="w-4 h-4 text-brand-500" />
              1. Register Commercial Pilot Applicant
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Brand Name (e.g. Namma Millet Kitchen)"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
              <input
                value={legalName}
                onChange={(e) => setLegalName(e.target.value)}
                placeholder="Legal Entity Name"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
              <input
                required
                value={fssai}
                onChange={(e) => setFssai(e.target.value)}
                placeholder="14-digit FSSAI License"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
              <input
                required
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="Merchant Contact Phone"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
              <input
                required
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="City"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
              <input
                required
                value={cuisine}
                onChange={(e) => setCuisine(e.target.value)}
                placeholder="Cuisine"
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
              />
            </div>
            <input
              required
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="Verified Kitchen Street Address"
              className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={!token}
              className="self-start px-4 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold disabled:opacity-50"
            >
              Submit Pilot Registration
            </button>
          </form>

          {/* Select & Verify Card */}
          <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
            <h2 className="text-sm font-bold flex items-center gap-2">
              <BadgeCheck className="w-4 h-4 text-brand-500" />
              2. Verification Gate &amp; Live Store Status
            </h2>
            {merchants.length === 0 ? (
              <EmptyState title="No Pilot Merchants Yet" description="Register a restaurant applicant on the left to begin onboarding." />
            ) : (
              <>
                <select
                  value={selectedId}
                  onChange={(e) => {
                    setSelectedId(e.target.value);
                    loadMerchantWorkspace(e.target.value);
                  }}
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2 text-xs"
                >
                  {merchants.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id} — {m.name} ({m.verification_status})
                    </option>
                  ))}
                </select>
                {activeMerchant && (
                  <div className="subtle-surface rounded-xl p-3.5 text-xs flex flex-col gap-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-semibold">
                        {activeMerchant.name} · <span className="text-stone-500">{activeMerchant.city}</span>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          activeMerchant.is_commercial_verified
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                            : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                        }`}
                      >
                        {activeMerchant.verification_status}
                      </span>
                    </div>
                    <div className="text-[11px] text-stone-500">
                      FSSAI: {activeMerchant.fssai_license} · Classification: {activeMerchant.merchant_classification} · Storefront:{" "}
                      <strong>{activeMerchant.is_open ? "OPEN" : "CLOSED"}</strong>
                    </div>
                    <div className="flex flex-wrap gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => toggleMerchantOpen(activeMerchant)}
                        className="px-3 py-1.5 rounded-lg border border-stone-300 dark:border-stone-700 text-xs font-semibold flex items-center gap-1 hover:bg-stone-100 dark:hover:bg-stone-800"
                      >
                        <Power className="w-3.5 h-3.5" />
                        {activeMerchant.is_open ? "Close Store" : "Open Store"}
                      </button>
                      {profile?.is_admin && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleVerify("COMMERCIAL_VERIFIED")}
                            className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
                          >
                            Approve COMMERCIAL_VERIFIED
                          </button>
                          <button
                            type="button"
                            onClick={() => handleVerify("SUSPENDED")}
                            className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700"
                          >
                            Suspend Merchant
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>

        {/* Analytics Cards */}
        {analytics && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="card-surface rounded-2xl p-4">
              <div className="text-[11px] text-stone-500 flex items-center gap-1">
                <Utensils className="w-3.5 h-3.5 text-brand-500" /> Verified Menu Coverage
              </div>
              <div className="text-xl font-bold mt-1">
                {analytics.menu_metrics.ingredient_declared_count} / {analytics.menu_metrics.total_dishes}
              </div>
              <div className="text-[11px] text-stone-500">{analytics.menu_metrics.ingredient_coverage_percent}% ingredient-declared</div>
            </div>
            <div className="card-surface rounded-2xl p-4">
              <div className="text-[11px] text-stone-500 flex items-center gap-1">
                <BarChart3 className="w-3.5 h-3.5 text-brand-500" /> Acceptance Rate
              </div>
              <div className="text-xl font-bold mt-1">{analytics.order_metrics.acceptance_rate_percent}%</div>
              <div className="text-[11px] text-stone-500">{analytics.order_metrics.total_orders} total pilot order(s)</div>
            </div>
            <div className="card-surface rounded-2xl p-4">
              <div className="text-[11px] text-stone-500 flex items-center gap-1">
                <IndianRupee className="w-3.5 h-3.5 text-brand-500" /> Gross Pilot Revenue
              </div>
              <div className="text-xl font-bold mt-1">₹{analytics.order_metrics.gross_revenue_inr}</div>
              <div className="text-[11px] text-stone-500">{analytics.order_metrics.delivered_orders} delivered</div>
            </div>
            <div className="card-surface rounded-2xl p-4">
              <div className="text-[11px] text-stone-500">Price Audit Updates</div>
              <div className="text-xl font-bold mt-1">{analytics.menu_metrics.price_updates_recorded}</div>
              <div className="text-[11px] text-stone-500">{analytics.menu_metrics.cross_contamination_certified_count} certified dishes</div>
            </div>
          </div>
        )}

        {/* Menu Import & Live Catalog Management */}
        {activeMerchant && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <form onSubmit={handleImportCsv} className="card-surface rounded-2xl p-5 flex flex-col gap-3">
              <h2 className="text-sm font-bold flex items-center gap-2">
                <FileSpreadsheet className="w-4 h-4 text-brand-500" />
                3. CSV / JSON Menu &amp; Allergen Import
              </h2>
              <textarea
                rows={5}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent p-3 font-mono text-[11px]"
              />
              <button
                type="submit"
                className="self-start px-4 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold"
              >
                Import CSV Menu to {activeMerchant.id}
              </button>
            </form>

            <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
              <h2 className="text-sm font-bold">4. Merchant Dishes (Live Pricing &amp; Availability)</h2>
              {dishes.length === 0 ? (
                <EmptyState title="No Pilot Dishes" description="Import dishes via CSV on the left." />
              ) : (
                <div className="flex flex-col gap-2 max-h-72 overflow-y-auto">
                  {dishes.map((d) => (
                    <div key={d.id} className="subtle-surface rounded-xl p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="font-semibold flex items-center gap-2">
                          {d.name} <SafetyBadge status={d.safety_status} />
                        </div>
                        <div className="text-[11px] text-stone-500">
                          ₹{d.price} {d.previous_price ? `(prev ₹${d.previous_price})` : ""} · Ingredients:{" "}
                          {d.ingredients.length ? d.ingredients.join(", ") : "None"} · CC: {d.cross_contamination_status}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => bumpDishPrice(d, 10)}
                          className="px-2 py-1 rounded-lg border border-stone-300 dark:border-stone-700 text-[11px] font-semibold hover:bg-stone-100 dark:hover:bg-stone-800"
                        >
                          +₹10
                        </button>
                        <button
                          type="button"
                          onClick={() => toggleDishAvail(d)}
                          className={`px-2 py-1 rounded-lg text-[11px] font-semibold ${
                            d.is_available ? "bg-emerald-600 text-white" : "bg-stone-300 text-stone-800"
                          }`}
                        >
                          {d.is_available ? "Available" : "Out of Stock"}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Order Fulfillment Queue */}
        {activeMerchant && (
          <div className="card-surface rounded-2xl p-5 flex flex-col gap-3">
            <h2 className="text-sm font-bold">5. Pilot Merchant Order Queue</h2>
            {orders.length === 0 ? (
              <EmptyState title="No Customer Pilot Orders" description="Customer orders placed after COMMERCIAL_VERIFIED approval appear here." />
            ) : (
              <div className="flex flex-col gap-2.5">
                {orders.map((o) => (
                  <div key={o.id} className="subtle-surface rounded-xl p-3.5 text-xs flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="font-semibold">
                        Order {o.id.slice(0, 8)} · ₹{o.total_amount} · Status: <span className="text-brand-600">{o.status}</span>
                      </div>
                      <div className="text-[11px] text-stone-500">
                        {o.items_snapshot.map((i) => `${i.quantity}x ${i.dish_name}`).join(", ")} · {o.delivery_address}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {o.status === "PLACED" && (
                        <>
                          <button
                            type="button"
                            onClick={() => orderDecision(o.id, "ACCEPT")}
                            className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-[11px] font-semibold"
                          >
                            Accept
                          </button>
                          <button
                            type="button"
                            onClick={() => orderDecision(o.id, "REJECT")}
                            className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-[11px] font-semibold"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {o.status === "ACCEPTED" && (
                        <button
                          type="button"
                          onClick={() => advanceOrder(o.id, "PREPARING")}
                          className="px-3 py-1.5 rounded-lg bg-brand-500 text-white text-[11px] font-semibold"
                        >
                          Mark Preparing
                        </button>
                      )}
                      {o.status === "PREPARING" && (
                        <button
                          type="button"
                          onClick={() => advanceOrder(o.id, "OUT_FOR_DELIVERY")}
                          className="px-3 py-1.5 rounded-lg bg-brand-500 text-white text-[11px] font-semibold"
                        >
                          Out For Delivery
                        </button>
                      )}
                      {o.status === "OUT_FOR_DELIVERY" && (
                        <button
                          type="button"
                          onClick={() => advanceOrder(o.id, "DELIVERED")}
                          className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-[11px] font-semibold"
                        >
                          Mark Delivered
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
