"use client";

import React from "react";
import { motion } from "framer-motion";
import type { TwiggyVisualState } from "@/hooks/useTwiggy";

export function TwiggyOrb({
  state = "idle",
  size = "md",
  onClick,
}: {
  state?: TwiggyVisualState;
  size?: "sm" | "md" | "lg";
  onClick?: () => void;
}) {
  const dim = size === "sm" ? "w-9 h-9" : size === "lg" ? "w-16 h-16" : "w-12 h-12";
  const ringColors: Record<TwiggyVisualState, string> = {
    idle: "from-violet-600 via-purple-500 to-brand-500 shadow-purple-500/30",
    listening: "from-rose-500 via-pink-500 to-purple-600 shadow-rose-500/40",
    thinking: "from-indigo-500 via-purple-600 to-cyan-500 shadow-indigo-500/35",
    executing: "from-amber-500 via-brand-500 to-purple-600 shadow-amber-500/40",
    approval: "from-emerald-500 via-teal-500 to-brand-500 shadow-emerald-500/35",
    speaking: "from-purple-600 via-fuchsia-500 to-orange-400 shadow-fuchsia-500/40",
    error: "from-red-600 to-rose-700 shadow-red-500/35",
  };

  const animate =
    state === "listening" || state === "speaking"
      ? { scale: [1, 1.09, 1], opacity: [0.9, 1, 0.9] }
      : state === "thinking" || state === "executing"
      ? { rotate: [0, 360] }
      : { scale: [1, 1.03, 1] };

  const transition =
    state === "thinking" || state === "executing"
      ? { repeat: Infinity, duration: 3, ease: "linear" as const }
      : { repeat: Infinity, duration: state === "idle" ? 3.2 : 1.1, ease: "easeInOut" as const };

  return (
    <motion.button
      type="button"
      onClick={onClick}
      aria-label={`Twiggy Assistant Orb (${state})`}
      animate={animate}
      transition={transition}
      className={`relative rounded-full bg-gradient-to-tr ${ringColors[state]} ${dim} shadow-lg flex items-center justify-center shrink-0 focus:outline-none focus:ring-2 focus:ring-purple-400`}
    >
      <span className="w-[64%] h-[64%] rounded-full bg-white/25 backdrop-blur-sm border border-white/40 flex items-center justify-center">
        {state === "speaking" || state === "listening" ? (
          <span className="flex items-end gap-0.5 h-3">
            <span className="w-0.5 bg-white rounded-full animate-pulse h-2" />
            <span className="w-0.5 bg-white rounded-full animate-bounce h-3" />
            <span className="w-0.5 bg-white rounded-full animate-pulse h-2" />
          </span>
        ) : (
          <span className="w-2 h-2 rounded-full bg-white/90" />
        )}
      </span>
    </motion.button>
  );
}
