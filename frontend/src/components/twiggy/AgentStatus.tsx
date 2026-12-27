"use client";

import React from "react";
import { AlertCircle, CheckCircle2, Cpu, Mic, ShieldAlert, Volume2 } from "lucide-react";
import type { TwiggyVisualState } from "@/hooks/useTwiggy";

export function AgentStatus({
  state,
  label,
  aiProvider,
  modelName,
  modelAvailable,
  ollamaOnline,
}: {
  state: TwiggyVisualState;
  label: string;
  aiProvider?: string;
  modelName?: string;
  modelAvailable?: boolean;
  ollamaOnline?: boolean;
}) {
  const isGeminiLive = aiProvider === "gemini" && Boolean(modelAvailable);
  const isLive = Boolean(ollamaOnline) || isGeminiLive;
  const badgeText = isGeminiLive
    ? "Gemini Live"
    : ollamaOnline
      ? "Ollama Live"
      : aiProvider === "gemini"
        ? "Gemini Key Needed"
        : "Local Fallback";
  const icon =
    state === "listening" ? (
      <Mic className="w-3.5 h-3.5 text-rose-500 animate-pulse" />
    ) : state === "speaking" ? (
      <Volume2 className="w-3.5 h-3.5 text-purple-600 animate-pulse" />
    ) : state === "approval" ? (
      <ShieldAlert className="w-3.5 h-3.5 text-amber-600" />
    ) : state === "error" ? (
      <AlertCircle className="w-3.5 h-3.5 text-red-600" />
    ) : state === "idle" ? (
      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
    ) : (
      <Cpu className="w-3.5 h-3.5 text-brand-500 animate-spin" />
    );

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] px-3 py-1.5 rounded-xl bg-stone-100/80 dark:bg-stone-900 border border-stone-200 dark:border-stone-800">
      <div className="flex items-center gap-1.5 font-medium text-stone-700 dark:text-stone-300">
        {icon}
        <span>{label}</span>
      </div>
      <div className="flex items-center gap-2 text-stone-500">
        <span>{modelName || "qwen3:4b"}</span>
        <span
          className={`px-1.5 py-0.5 rounded font-semibold ${
            isLive
              ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
              : "bg-stone-200 text-stone-600 dark:bg-stone-800 dark:text-stone-300"
          }`}
        >
          {badgeText}
        </span>
      </div>
    </div>
  );
}
