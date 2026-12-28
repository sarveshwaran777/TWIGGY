"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";

export function SafetyBadge({ status }: { status?: string | null }) {
  const s = (status || "UNKNOWN").toUpperCase();
  if (s === "PASS") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200/80 bg-emerald-50 px-2 py-0.5 text-[10.5px] font-bold tracking-wide text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300">
        <ShieldCheck className="h-3 w-3" /> PASS
      </span>
    );
  }
  if (s === "BLOCKED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rose-200/80 bg-rose-50 px-2 py-0.5 text-[10.5px] font-bold tracking-wide text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300">
        <ShieldAlert className="h-3 w-3" /> BLOCKED
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-amber-200/80 bg-amber-50 px-2 py-0.5 text-[10.5px] font-bold tracking-wide text-amber-700 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300">
      <ShieldQuestion className="h-3 w-3" /> UNKNOWN
    </span>
  );
}

export function DietBadge({ vegType, jain }: { vegType: string; jain?: boolean }) {
  const isVeg = vegType === "veg";
  const isEgg = vegType === "egg" || vegType === "eggetarian";
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-stone-600 dark:text-stone-300">
      <span
        className={`flex h-3.5 w-3.5 items-center justify-center rounded-[4px] border-2 ${
          isVeg ? "border-emerald-600" : isEgg ? "border-amber-500" : "border-rose-600"
        }`}
      >
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            isVeg ? "bg-emerald-600" : isEgg ? "bg-amber-500" : "bg-rose-600"
          }`}
        />
      </span>
      <span className="capitalize">{vegType}</span>
      {jain && (
        <span className="rounded-md bg-orange-100 px-1.5 py-0.5 text-[9.5px] font-bold tracking-wide text-orange-800 dark:bg-orange-950/60 dark:text-orange-300">
          JAIN
        </span>
      )}
    </span>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="card-surface flex flex-col items-center gap-3 rounded-2xl px-6 py-12 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-600 dark:bg-brand-950/60 dark:text-brand-300">
        <CheckCircle2 className="h-6 w-6" />
      </div>
      <h3 className="font-display text-xl font-semibold">{title}</h3>
      <p className="max-w-md text-sm leading-relaxed text-stone-500 dark:text-stone-400">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-200">
      <AlertTriangle className="h-4 w-4 shrink-0" />
      <span>{message}</span>
    </div>
  );
}
