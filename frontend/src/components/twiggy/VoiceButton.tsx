"use client";

import React from "react";
import { Mic, MicOff } from "lucide-react";

export function VoiceButton({
  listening,
  disabled,
  language,
  onToggle,
}: {
  listening: boolean;
  disabled?: boolean;
  language: string;
  onToggle: () => void;
}) {
  const label = listening
    ? "Listening..."
    : language === "ta-IN"
    ? "பேசுங்கள்"
    : language === "hi-IN"
    ? "बोलें"
    : "Speak";

  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onToggle}
      aria-label={listening ? "Stop voice input" : "Start voice command"}
      className={`px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center gap-1.5 transition shrink-0 ${
        listening
          ? "bg-rose-600 text-white animate-pulse"
          : "border border-stone-300 dark:border-stone-700 hover:border-purple-500 disabled:opacity-50"
      }`}
    >
      {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4 text-purple-600" />}
      <span>{label}</span>
    </button>
  );
}
