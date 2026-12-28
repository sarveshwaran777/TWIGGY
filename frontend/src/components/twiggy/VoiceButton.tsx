"use client";

import React from "react";
import { AudioLines, MicOff } from "lucide-react";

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
  const titleLabel = listening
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
      title={titleLabel}
      aria-label={listening ? "Stop voice input" : "Start voice command"}
      className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full shadow-sm transition disabled:opacity-50 ${
        listening
          ? "animate-pulse bg-gradient-to-br from-rose-500 to-fuchsia-600 text-white shadow-rose-500/30"
          : "bg-gradient-to-br from-violet-500 to-purple-600 text-white shadow-violet-500/30 hover:brightness-110"
      }`}
    >
      {listening ? <MicOff className="h-4 w-4" /> : <AudioLines className="h-4 w-4" />}
    </button>
  );
}
