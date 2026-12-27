"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, Plus, ShieldAlert, Users } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EmptyState, ErrorBanner, SafetyBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface GroupDetail {
  group_id: string;
  name: string;
  city: string;
  invite_token: string | null;
  restaurant_id: string | null;
  restaurant_name: string | null;
  members: Array<{
    user_id: string;
    display_name: string;
    is_organizer: boolean;
    is_self: boolean;
    my_diet?: string;
    my_allergens?: string[];
  }>;
  items: Array<{
    id: string;
    dish_id: string;
    dish_name: string;
    member_display_name: string;
    quantity: number;
    line_total: number;
    safety_status: string;
  }>;
  total_amount: number;
  eta_minutes: number;
  contributions: Array<{ display_name: string; items_subtotal: number; delivery_fee_share: number; estimated_share: number }>;
  conflict_alerts: Array<{ dish_id: string; dish_name: string; warning: string }>;
  privacy_guarantee: string;
}

export default function GroupsPage() {
  const router = useRouter();
  const { token, profile, refreshCart, notify } = useAuth();
  const [groups, setGroups] = useState<GroupDetail[]>([]);
  const [selected, setSelected] = useState<GroupDetail | null>(null);
  const [newName, setNewName] = useState("Team Dinner");
  const [budgetCap, setBudgetCap] = useState(500);
  const [joinId, setJoinId] = useState("");
  const [joinToken, setJoinToken] = useState("");
  const [dishId, setDishId] = useState("D0453");
  const [sharedItem, setSharedItem] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadGroups() {
    if (!token) return;
    try {
      const list = await apiFetch<GroupDetail[]>("/api/groups");
      setGroups(list);
      if (list.length > 0 && !selected) setSelected(list[0]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load groups");
    }
  }

  useEffect(() => {
    loadGroups();
  }, [token]);

  async function createGroup(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const g = await apiFetch<GroupDetail>("/api/groups", {
        method: "POST",
        body: { name: newName, city: profile?.city || "Bengaluru", max_budget_per_person: budgetCap },
      });
      setGroups((prev) => [g, ...prev]);
      setSelected(g);
      notify("Group session created.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  }

  async function joinGroup(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const g = await apiFetch<GroupDetail>(`/api/groups/${joinId}/join`, {
        method: "POST",
        body: { invite_token: joinToken },
      });
      await loadGroups();
      setSelected(g);
      notify("Joined group session.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Join failed");
    }
  }

  async function addDishToGroup(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setError(null);
    try {
      const g = await apiFetch<GroupDetail>(`/api/groups/${selected.group_id}/items`, {
        method: "POST",
        body: { dish_id: dishId, quantity: 1, shared_across_group: sharedItem },
      });
      setSelected(g);
      notify("Item added to group basket.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Item blocked by group safety or budget");
    }
  }

  async function organizerPreview() {
    if (!selected) return;
    setError(null);
    try {
      await apiFetch(`/api/groups/${selected.group_id}/preview`, { method: "POST" });
      await refreshCart();
      notify("Group basket loaded for organizer confirmation.", "success");
      router.push("/orders/preview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Users className="w-6 h-6 text-brand-500" />
            Group Genie (Collaborative Ordering)
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Private individual dietary & allergen enforcement, anonymized conflict detection, and transparent cost splitting.
          </p>
        </div>

        <ErrorBanner message={error} />

        {!token ? (
          <EmptyState title="Sign in required" description="Sign in to create or join collaborative group sessions." />
        ) : (
          <div className="grid lg:grid-cols-3 gap-5">
            <div className="flex flex-col gap-4">
              <form onSubmit={createGroup} className="card-surface rounded-2xl p-4 flex flex-col gap-3 text-xs">
                <div className="font-bold text-sm">Create Group Session</div>
                <input
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Group Name"
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
                />
                <input
                  type="number"
                  value={budgetCap}
                  onChange={(e) => setBudgetCap(Number(e.target.value))}
                  placeholder="Max budget/person (₹)"
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
                />
                <button type="submit" className="px-3 py-2 rounded-xl bg-brand-500 text-white font-semibold">
                  Create Group
                </button>
              </form>

              <form onSubmit={joinGroup} className="card-surface rounded-2xl p-4 flex flex-col gap-3 text-xs">
                <div className="font-bold text-sm">Join via Invite</div>
                <input
                  value={joinId}
                  onChange={(e) => setJoinId(e.target.value)}
                  placeholder="Group ID"
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
                />
                <input
                  value={joinToken}
                  onChange={(e) => setJoinToken(e.target.value)}
                  placeholder="Invite Token (grp_...)"
                  className="rounded-xl border border-stone-300 dark:border-stone-700 bg-transparent px-3 py-2"
                />
                <button type="submit" className="px-3 py-2 rounded-xl subtle-surface font-semibold">
                  Join Group
                </button>
              </form>

              <div className="card-surface rounded-2xl p-4 flex flex-col gap-2">
                <div className="font-bold text-xs uppercase text-stone-400">Your Groups</div>
                {groups.map((g) => (
                  <button
                    key={g.group_id}
                    type="button"
                    onClick={() => setSelected(g)}
                    className={`text-left px-3 py-2 rounded-xl text-xs border ${
                      selected?.group_id === g.group_id
                        ? "bg-brand-50 border-brand-400 dark:bg-brand-950/50"
                        : "subtle-surface"
                    }`}
                  >
                    <div className="font-semibold">{g.name}</div>
                    <div className="text-[11px] text-stone-500">{g.members.length} members · ₹{g.total_amount}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="lg:col-span-2">
              {selected ? (
                <div className="card-surface rounded-2xl p-6 flex flex-col gap-5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="font-bold text-lg">{selected.name}</h2>
                      <div className="text-stone-500 font-mono text-[11px]">
                        Group ID: {selected.group_id} {selected.invite_token ? `· Invite: ${selected.invite_token}` : ""}
                      </div>
                    </div>
                    {selected.members.some((m) => m.is_self && m.is_organizer) && selected.items.length > 0 && (
                      <button
                        type="button"
                        onClick={organizerPreview}
                        className="px-4 py-2 rounded-xl bg-brand-500 text-white font-semibold"
                      >
                        Organizer Checkout Preview
                      </button>
                    )}
                  </div>

                  <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 px-3 py-2 flex items-center gap-2 text-emerald-800 dark:text-emerald-200">
                    <Lock className="w-4 h-4 shrink-0" />
                    <span>{selected.privacy_guarantee}</span>
                  </div>

                  {selected.conflict_alerts.map((ca, i) => (
                    <div key={i} className="rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 px-3 py-2 flex items-center gap-2 text-amber-800 dark:text-amber-200">
                      <ShieldAlert className="w-4 h-4 shrink-0" />
                      <span>{ca.warning}</span>
                    </div>
                  ))}

                  <form onSubmit={addDishToGroup} className="subtle-surface rounded-xl p-3 flex flex-wrap items-center gap-3">
                    <input
                      value={dishId}
                      onChange={(e) => setDishId(e.target.value)}
                      placeholder="Dish ID (e.g. D0453)"
                      className="rounded-lg border border-stone-300 dark:border-stone-700 bg-white dark:bg-stone-900 px-3 py-1.5"
                    />
                    <label className="flex items-center gap-1.5 font-medium">
                      <input type="checkbox" checked={sharedItem} onChange={(e) => setSharedItem(e.target.checked)} />
                      Shared across all members (enforces everyone&apos;s restrictions)
                    </label>
                    <button type="submit" className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-500 text-white font-semibold">
                      <Plus className="w-3.5 h-3.5" /> Add Dish
                    </button>
                  </form>

                  <div className="grid sm:grid-cols-2 gap-4">
                    <div>
                      <div className="font-bold mb-2">Participants ({selected.members.length})</div>
                      <div className="flex flex-col gap-2">
                        {selected.members.map((m) => (
                          <div key={m.user_id} className="subtle-surface rounded-xl p-2.5">
                            <div className="font-semibold">
                              {m.display_name} {m.is_organizer ? "(Organizer)" : ""} {m.is_self ? "(You)" : ""}
                            </div>
                            <div className="text-[11px] text-stone-500">
                              {m.is_self
                                ? `Your private profile: ${m.my_diet}, allergens: ${m.my_allergens?.join(", ") || "none"}`
                                : "Private dietary & allergen profile hidden"}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div>
                      <div className="font-bold mb-2">Individual Cost Split</div>
                      <div className="flex flex-col gap-2">
                        {selected.contributions.map((c, idx) => (
                          <div key={idx} className="subtle-surface rounded-xl p-2.5 flex justify-between">
                            <span>{c.display_name}</span>
                            <span className="font-bold">₹{c.estimated_share}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div>
                    <div className="font-bold mb-2">Shared Basket Items ({selected.items.length})</div>
                    <div className="flex flex-col gap-2">
                      {selected.items.map((it) => (
                        <div key={it.id} className="border border-stone-200 dark:border-stone-800 rounded-xl p-2.5 flex items-center justify-between">
                          <div>
                            <span className="font-semibold">{it.dish_name}</span> · added by {it.member_display_name}
                          </div>
                          <div className="flex items-center gap-2">
                            <SafetyBadge status={it.safety_status} />
                            <span className="font-bold">₹{it.line_total}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                <EmptyState title="Select or create a group" description="Coordinate 5-person meals without leaking individual dietary or allergen records." />
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
