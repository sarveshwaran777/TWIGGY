"use client";

import React from "react";
import { motion } from "framer-motion";
import { Sparkles } from "lucide-react";
import type { TwiggyVisualState } from "@/hooks/useTwiggy";

export function TwiggyOrb({
  state = "idle",
  size = "md",
  onClick,
}: {
  state?: TwiggyVisualState;
  size?: "xs" | "sm" | "md" | "lg" | "xl";
  onClick?: () => void;
}) {
  const dim =
    size === "xs"
      ? "w-8 h-8"
      : size === "sm"
      ? "w-10 h-10"
      : size === "lg"
      ? "w-[78px] h-[78px]"
      : size === "xl"
      ? "w-[152px] h-[152px] sm:w-[172px] sm:h-[172px]"
      : "w-12 h-12";

  const halo =
    size === "xs"
      ? "w-10 h-10"
      : size === "sm"
      ? "w-14 h-14"
      : size === "lg"
      ? "w-[116px] h-[116px]"
      : size === "xl"
      ? "w-[220px] h-[220px] sm:w-[248px] sm:h-[248px]"
      : "w-[70px] h-[70px]";

  const auraGradient: Record<TwiggyVisualState, string> = {
    idle: "radial-gradient(circle at 30% 25%, #ffffff 0%, #ede9fe 26%, #d8b4fe 52%, #a5b4fc 78%, #67e8f9 100%)",
    listening: "radial-gradient(circle at 32% 26%, #ffffff 0%, #fce7f3 22%, #e879f9 55%, #8b5cf6 82%, #38bdf8 100%)",
    thinking: "radial-gradient(circle at 30% 25%, #ffffff 0%, #e0e7ff 28%, #a78bfa 56%, #7c3aed 82%, #67e8f9 100%)",
    executing: "radial-gradient(circle at 30% 25%, #ffffff 0%, #f3e8ff 24%, #c084fc 54%, #6366f1 84%, #2dd4bf 100%)",
    approval: "radial-gradient(circle at 30% 25%, #ffffff 0%, #d1fae5 28%, #a7f3d0 55%, #8b5cf6 85%, #67e8f9 100%)",
    speaking: "radial-gradient(circle at 30% 25%, #ffffff 0%, #fae8ff 25%, #c084fc 52%, #7c3aed 82%, #38bdf8 100%)",
    error: "radial-gradient(circle at 30% 25%, #ffffff 0%, #ffe4e6 30%, #fb7185 60%, #9f1239 95%)",
  };

  const haloTone: Record<TwiggyVisualState, string> = {
    idle: "bg-violet-400/35",
    listening: "bg-fuchsia-400/45",
    thinking: "bg-indigo-400/40",
    executing: "bg-purple-400/40",
    approval: "bg-emerald-400/35",
    speaking: "bg-fuchsia-400/45",
    error: "bg-rose-400/40",
  };

  const animate =
    state === "listening" || state === "speaking"
      ? { scale: [1, 1.07, 1] }
      : state === "thinking" || state === "executing"
      ? { scale: [1, 1.04, 1] }
      : { scale: [1, 1.025, 1] };

  const transition =
    state === "thinking" || state === "executing"
      ? { repeat: Infinity, duration: 1.5, ease: "easeInOut" as const }
      : { repeat: Infinity, duration: state === "idle" ? 3.6 : 1.15, ease: "easeInOut" as const };

  const isSpinning = state === "thinking" || state === "executing";
  const showOrbit = size === "lg" || size === "xl";

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`Twiggy Assistant Orb (${state})`}
      className={`group relative inline-flex shrink-0 items-center justify-center rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 focus-visible:ring-offset-2 focus-visible:ring-offset-transparent ${dim}`}
    >
      <motion.span
        aria-hidden
        className={`pointer-events-none absolute ${halo} rounded-full blur-2xl ${haloTone[state]}`}
        animate={{ opacity: [0.45, 0.9, 0.45], scale: [0.92, 1.08, 0.92] }}
        transition={{ repeat: Infinity, duration: state === "idle" ? 3.6 : 1.3, ease: "easeInOut" }}
      />

      {showOrbit && (
        <>
          <motion.span
            aria-hidden
            className="pointer-events-none absolute -inset-3 rounded-full border border-white/60 shadow-[inset_0_0_14px_rgba(167,139,250,0.35)] dark:border-violet-400/25"
            animate={{ rotate: isSpinning ? 360 : [0, 8, 0] }}
            transition={
              isSpinning
                ? { repeat: Infinity, duration: 4.5, ease: "linear" }
                : { repeat: Infinity, duration: 5.5, ease: "easeInOut" }
            }
          />
          <motion.span
            aria-hidden
            className="pointer-events-none absolute -inset-6 rounded-full border border-violet-300/35 dark:border-violet-500/20"
            animate={{ scale: [0.98, 1.04, 0.98], opacity: [0.35, 0.75, 0.35] }}
            transition={{ repeat: Infinity, duration: state === "listening" ? 1.2 : 3.8, ease: "easeInOut" }}
          />
        </>
      )}

      <motion.span
        animate={animate}
        transition={transition}
        style={{ backgroundImage: auraGradient[state] }}
        className="relative flex h-full w-full items-center justify-center overflow-hidden rounded-full border border-white/80 shadow-[0_14px_34px_rgba(124,58,237,0.32),inset_-8px_-12px_22px_rgba(109,40,217,0.22),inset_8px_10px_18px_rgba(255,255,255,0.85)]"
      >
        <span
          aria-hidden
          className="pointer-events-none absolute left-[16%] top-[12%] h-[34%] w-[44%] -rotate-12 rounded-full bg-white/70 blur-[2px]"
        />
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-[12%] right-[14%] h-[32%] w-[42%] rounded-full bg-cyan-300/35 blur-md"
        />

        {state === "speaking" || state === "listening" ? (
          <span className="relative z-10 flex h-4 items-end gap-[3px]">
            <motion.span
              className="w-[3px] rounded-full bg-violet-700/85"
              animate={{ height: ["35%", "100%", "45%", "90%", "35%"] }}
              transition={{ repeat: Infinity, duration: 0.85, ease: "easeInOut" }}
            />
            <motion.span
              className="w-[3px] rounded-full bg-violet-700/90"
              animate={{ height: ["75%", "35%", "100%", "50%", "75%"] }}
              transition={{ repeat: Infinity, duration: 0.75, ease: "easeInOut" }}
            />
            <motion.span
              className="w-[3px] rounded-full bg-violet-700/85"
              animate={{ height: ["45%", "95%", "30%", "100%", "45%"] }}
              transition={{ repeat: Infinity, duration: 0.95, ease: "easeInOut" }}
            />
          </span>
        ) : isSpinning ? (
          <motion.span
            className="relative z-10 block h-4 w-4 rounded-full border-2 border-violet-700 border-t-transparent"
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 0.85, ease: "linear" }}
          />
        ) : size !== "xs" ? (
          <Sparkles className="relative z-10 h-4 w-4 text-violet-700/75 drop-shadow-sm transition group-hover:scale-110" />
        ) : null}
      </motion.span>
    </button>
  );
}
