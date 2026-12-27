"use client";

import React from "react";
import { AlertTriangle, Check, ShieldCheck, X } from "lucide-react";
import type { TwiggyPendingProposal } from "@/hooks/useTwiggy";

export function ApprovalCard({
  proposal,
  disabled,
  onConfirm,
  onCancel,
}: {
  proposal: TwiggyPendingProposal;
  disabled?: boolean;
  onConfirm: (id: string) => void;
  onCancel: (id: string) => void;
}) {
  const prev = proposal.preview_summary || {};
  const isPending = proposal.status === "PENDING";

  return (
    <div className="max-w-xl w-full card-surface rounded-xl p-3.5 border-2 border-amber-300 dark:border-amber-700 text-xs flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <span className="font-bold text-sm flex items-center gap-1.5">
          <ShieldCheck className="w-4 h-4 text-emerald-600" />
          Human Approval Required ({proposal.action})
        </span>
        <span
          className={`px-2 py-0.5 rounded font-bold text-[10px] ${
            isPending
              ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
              : proposal.status === "EXECUTED"
              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
              : proposal.status === "EXPIRED" || proposal.status === "REJECTED"
              ? "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300"
              : "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-300"
          }`}
        >
          {proposal.status}
        </span>
      </div>

      <div className="text-stone-700 dark:text-stone-300">
        {proposal.action === "remove_cart_item"
          ? `Remove ${String(prev.removed_quantity || prev.quantity || 1)}x `
          : proposal.action === "update_cart_item" && prev.old_quantity !== undefined
          ? `Update ${String(prev.old_quantity)}x → ${String(prev.new_quantity || prev.quantity || 1)}x `
          : `${String(prev.quantity || 1)}x `}
        <strong>{String(prev.dish_name || prev.dish_id || "Item")}</strong>
        {prev.restaurant_name ? ` from ${String(prev.restaurant_name)}` : ""}
        {prev.estimated_line_total !== undefined ? ` · ₹${String(prev.estimated_line_total)}` : ""}
        {prev.safety_status ? ` · Allergy Shield: ${String(prev.safety_status)}` : ""}
      </div>

      {prev.cross_contamination_status === "UNKNOWN" && (
        <div className="flex items-start gap-1.5 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 px-2.5 py-1.5 text-[11px] text-amber-800 dark:text-amber-200">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span>Cross-contamination status is UNKNOWN — allergen-free prep is not verified.</span>
        </div>
      )}

      {isPending && (
        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onConfirm(proposal.proposal_id)}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-semibold"
          >
            <Check className="w-3.5 h-3.5" /> Confirm Cart Update
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onCancel(proposal.proposal_id)}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 dark:border-stone-700 hover:bg-stone-100 dark:hover:bg-stone-800 font-semibold"
          >
            <X className="w-3.5 h-3.5" /> Cancel
          </button>
        </div>
      )}
    </div>
  );
}
