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
      <Mic className="h-3.5 w-3.5 animate-pulse text-fuchsia-600" />
    ) : state === "speaking" ? (
      <Volume2 className="h-3.5 w-3.5 animate-pulse text-violet-600" />
    ) : state === "approval" ? (
      <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
    ) : state === "error" ? (
      <AlertCircle className="h-3.5 w-3.5 text-rose-600" />
    ) : state === "idle" ? (
      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
    ) : (
      <Cpu className="h-3.5 w-3.5 animate-spin text-violet-600" />
    );

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-white/80 bg-white/75 px-3.5 py-2 text-[11px] shadow-sm backdrop-blur-md dark:border-violet-900/40 dark:bg-stone-900/65">
      <div className="flex items-center gap-1.5 font-semibold text-stone-700 dark:text-stone-200">
        {icon}
        <span>{label}</span>
      </div>
      <div className="flex items-center gap-2 text-stone-500 dark:text-stone-400">
        <span className="inline-flex items-center gap-1 rounded-full bg-violet-100/70 px-2 py-0.5 font-mono text-[10px] text-violet-800 dark:bg-violet-950/60 dark:text-violet-300">
          {modelName || "qwen3:4b"}
        </span>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
            isLive
              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
              : "bg-stone-200/80 text-stone-600 dark:bg-stone-800 dark:text-stone-300"
          }`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${isLive ? "bg-emerald-500" : "bg-stone-400"}`} />
          {badgeText}
        </span>
      </div>
    </div>
  );
}
