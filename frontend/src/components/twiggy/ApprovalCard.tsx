"use client";

import React from "react";
import { AlertTriangle, Check, MapPin, ShieldAlert, ShieldCheck, X } from "lucide-react";
import type { TwiggyPendingProposal } from "@/hooks/useTwiggy";

interface CheckoutPreviewItem {
  dish_id?: string;
  dish_name?: string;
  quantity?: number;
  unit_price?: number;
  line_total?: number;
}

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
  const isCheckout = proposal.action === "place_order";
  const checkoutItems: CheckoutPreviewItem[] = Array.isArray(prev.items)
    ? (prev.items as CheckoutPreviewItem[])
    : [];
  const requiresHighValueAck = Boolean(prev.requires_high_value_ack);

  const statusTone = isPending
    ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
    : proposal.status === "EXECUTED"
    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
    : proposal.status === "EXPIRED" || proposal.status === "REJECTED" || proposal.status === "FAILED"
    ? "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
    : "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-300";

  return (
    <div className="card-surface flex w-full max-w-xl flex-col gap-3 overflow-hidden rounded-2xl border-amber-300/80 text-xs dark:border-amber-800/60">
      <div className="flex items-center justify-between gap-2 border-b border-amber-200/70 bg-gradient-to-r from-amber-50 to-orange-50/60 px-4 py-3 dark:border-amber-900/50 dark:from-amber-950/30 dark:to-orange-950/20">
        <span className="flex items-center gap-2 text-[13px] font-bold text-stone-900 dark:text-stone-100">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-500/15 text-amber-700 dark:text-amber-300">
            <ShieldAlert className="h-4 w-4" />
          </span>
          {isCheckout ? "Human Approval Required (Place Order)" : `Human Approval Required (${proposal.action})`}
        </span>
        <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-[10px] font-bold tracking-wide ${statusTone}`}>
          {proposal.status}
        </span>
      </div>

      <div className="flex flex-col gap-3 px-4 pb-4">
        {isCheckout ? (
          <div className="flex flex-col gap-2.5 text-stone-700 dark:text-stone-300">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[13px] font-bold text-stone-900 dark:text-stone-100">
                {String(prev.restaurant_name || prev.restaurant_id || "Restaurant")}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-stone-500 dark:text-stone-400">
                {prev.item_count !== undefined && <span>{String(prev.item_count)} item(s)</span>}
                {prev.eta_minutes !== undefined && (
                  <>
                    <span className="text-stone-300 dark:text-stone-700">·</span>
                    <span>ETA {String(prev.eta_minutes)} min</span>
                  </>
                )}
              </div>
            </div>
            {checkoutItems.length > 0 && (
              <ul className="flex flex-col gap-1.5 rounded-xl border border-stone-200/80 bg-white/60 px-3 py-2.5 dark:border-stone-800 dark:bg-stone-900/40">
                {checkoutItems.map((item, idx) => (
                  <li key={`${String(item.dish_id || idx)}-${idx}`} className="flex justify-between gap-2">
                    <span>
                      <span className="mr-1.5 font-semibold text-stone-400">{String(item.quantity ?? 1)}×</span>
                      {String(item.dish_name || item.dish_id || "Item")}
                    </span>
                    {item.line_total !== undefined && (
                      <span className="font-semibold tabular-nums">₹{String(item.line_total)}</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 rounded-xl bg-stone-100/70 px-3 py-2.5 dark:bg-stone-900/50">
              <span className="text-stone-500 dark:text-stone-400">Subtotal</span>
              <span className="text-right font-medium tabular-nums">₹{String(prev.subtotal ?? 0)}</span>
              <span className="text-stone-500 dark:text-stone-400">Tax</span>
              <span className="text-right font-medium tabular-nums">₹{String(prev.tax_amount ?? 0)}</span>
              <span className="text-stone-500 dark:text-stone-400">Delivery fee</span>
              <span className="text-right font-medium tabular-nums">₹{String(prev.delivery_fee ?? 0)}</span>
              {Number(prev.discount_amount || 0) > 0 && (
                <>
                  <span className="text-stone-500 dark:text-stone-400">Discount</span>
                  <span className="text-right font-medium tabular-nums">-₹{String(prev.discount_amount ?? 0)}</span>
                </>
              )}
              <span className="mt-1 border-t border-dashed border-stone-300 pt-1.5 font-bold text-stone-900 dark:border-stone-700 dark:text-stone-100">
                Total payable
              </span>
              <span className="mt-1 border-t border-dashed border-stone-300 pt-1.5 text-right text-sm font-bold tabular-nums text-stone-900 dark:border-stone-700 dark:text-stone-100">
                ₹{String(prev.total_amount ?? 0)}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-stone-500 dark:text-stone-400">
              {Boolean(prev.safety_status) && (
                <span className="inline-flex items-center gap-1">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Allergy Shield: {String(prev.safety_status)}
                </span>
              )}
              {Boolean(prev.delivery_address) && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5" />
                  Deliver to: {String(prev.delivery_address)}
                  {prev.delivery_city ? `, ${String(prev.delivery_city)}` : ""}
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="rounded-xl border border-stone-200/80 bg-white/60 px-3 py-2.5 text-[13px] text-stone-700 dark:border-stone-800 dark:bg-stone-900/40 dark:text-stone-300">
            {proposal.action === "remove_cart_item"
              ? `Remove ${String(prev.removed_quantity || prev.quantity || 1)}x `
              : proposal.action === "update_cart_item" && prev.old_quantity !== undefined
              ? `Update ${String(prev.old_quantity)}x → ${String(prev.new_quantity || prev.quantity || 1)}x `
              : `${String(prev.quantity || 1)}x `}
            <strong className="text-stone-900 dark:text-stone-100">
              {String(prev.dish_name || prev.dish_id || "Item")}
            </strong>
            {prev.restaurant_name ? ` from ${String(prev.restaurant_name)}` : ""}
            {prev.estimated_line_total !== undefined ? ` · ₹${String(prev.estimated_line_total)}` : ""}
            {prev.safety_status ? ` · Allergy Shield: ${String(prev.safety_status)}` : ""}
          </div>
        )}

        {requiresHighValueAck && (
          <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] leading-relaxed text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              High-value order: total exceeds ₹{String(prev.high_value_threshold ?? "")}. Confirming is your explicit
              approval to place it.
            </span>
          </div>
        )}

        {prev.cross_contamination_status === "UNKNOWN" && (
          <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>Cross-contamination status is UNKNOWN — allergen-free prep is not verified.</span>
          </div>
        )}

        {isPending && (
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <button
              type="button"
              disabled={disabled}
              onClick={() => onConfirm(proposal.proposal_id)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Check className="h-3.5 w-3.5" /> {isCheckout ? "Confirm & Place Order" : "Confirm Cart Update"}
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onCancel(proposal.proposal_id)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 px-3.5 py-2 text-xs font-semibold text-stone-600 transition hover:bg-stone-100 disabled:opacity-50 dark:border-stone-700 dark:text-stone-300 dark:hover:bg-stone-800"
            >
              <X className="h-3.5 w-3.5" /> {isCheckout ? "Cancel Checkout" : "Cancel"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
