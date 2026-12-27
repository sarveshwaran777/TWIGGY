"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";

export function SafetyBadge({ status }: { status?: string | null }) {
  const s = (status || "UNKNOWN").toUpperCase();
  if (s === "PASS") {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
        <ShieldCheck className="w-3.5 h-3.5" /> PASS
      </span>
    );
  }
  if (s === "BLOCKED") {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300 border border-red-200 dark:border-red-800">
        <ShieldAlert className="w-3.5 h-3.5" /> BLOCKED
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
      <ShieldQuestion className="w-3.5 h-3.5" /> UNKNOWN
    </span>
  );
}

export function DietBadge({ vegType, jain }: { vegType: string; jain?: boolean }) {
  const isVeg = vegType === "veg";
  const isEgg = vegType === "egg";
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-600 dark:text-stone-300">
      <span
        className={`w-2.5 h-2.5 rounded-sm border ${
          isVeg
            ? "bg-emerald-500 border-emerald-700"
            : isEgg
            ? "bg-amber-400 border-amber-700"
            : "bg-rose-500 border-rose-700"
        }`}
      />
      <span className="capitalize">{vegType}</span>
      {jain && (
        <span className="px-1.5 py-0.5 rounded bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300 text-[10px] font-semibold">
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
    <div className="card-surface rounded-2xl p-8 text-center flex flex-col items-center gap-3">
      <CheckCircle2 className="w-9 h-9 text-brand-500 opacity-80" />
      <h3 className="text-base font-semibold">{title}</h3>
      <p className="text-sm text-stone-500 dark:text-stone-400 max-w-md">{description}</p>
      {action}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/60 px-4 py-3 text-sm text-red-800 dark:text-red-200 flex items-center gap-2">
      <AlertTriangle className="w-4 h-4 shrink-0" />
      <span>{message}</span>
    </div>
  );
}
