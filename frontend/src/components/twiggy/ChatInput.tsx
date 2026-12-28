"use client";

import React, { useState } from "react";
import { ArrowRight, Plus, X } from "lucide-react";
import { VoiceButton } from "@/components/twiggy/VoiceButton";

const SUGGESTION_CHIPS = [
  "Find veg South Indian dinner under 300",
  "₹300க்கு குறைவான சைவ தோசை காட்டு",
  "Verkadalai illaama veg saapadu kaattu",
  "मुझे 300 रुपये के अंदर कम तीखा पनीर चाहिए",
  "View my cart",
  "Track my order",
];

export function ChatInput({
  disabled,
  listening,
  language,
  transcriptPreview,
  onSend,
  onToggleVoice,
}: {
  disabled?: boolean;
  listening: boolean;
  language: string;
  transcriptPreview?: string;
  onSend: (text: string) => void;
  onToggleVoice: () => void;
}) {
  const [text, setText] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const displayValue = listening && transcriptPreview ? transcriptPreview : text;

  const placeholder =
    language === "ta-IN"
      ? "தமிழ் அல்லது Tanglish-ல் கேளுங்கள்: 'தோசை காட்டு'..."
      : language === "hi-IN"
      ? "बोलें या लिखें: 'मुझे कम तीखा पनीर चाहिए'..."
      : "Ask me anything...";

  return (
    <div className="flex flex-col gap-2">
      {drawerOpen && (
        <div className="flex flex-wrap gap-1.5 rounded-2xl border border-white/80 bg-white/85 p-2.5 shadow-sm backdrop-blur-md dark:border-violet-900/40 dark:bg-stone-900/80">
          {SUGGESTION_CHIPS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              disabled={disabled}
              onClick={() => {
                setDrawerOpen(false);
                onSend(prompt);
              }}
              className="rounded-full border border-violet-200/80 bg-violet-50/70 px-3 py-1 text-[11px] font-medium text-violet-800 transition hover:bg-violet-100 disabled:opacity-50 dark:border-violet-800/60 dark:bg-violet-950/50 dark:text-violet-200"
            >
              {prompt}
            </button>
          ))}
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim() || disabled) return;
          onSend(text);
          setText("");
          setDrawerOpen(false);
        }}
        className="flex items-center gap-2 rounded-full border border-white/90 bg-white/90 p-1.5 pl-2.5 shadow-[0_8px_30px_rgba(124,58,237,0.12)] backdrop-blur-xl transition focus-within:border-violet-400 focus-within:ring-4 focus-within:ring-violet-500/15 dark:border-violet-900/50 dark:bg-stone-900/90"
      >
        <button
          type="button"
          onClick={() => setDrawerOpen((v) => !v)}
          aria-label="Toggle quick food prompts"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-violet-50 text-violet-700 transition hover:bg-violet-100 dark:bg-violet-950/60 dark:text-violet-300 dark:hover:bg-violet-900/70"
        >
          {drawerOpen ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
        </button>

        <input
          type="text"
          value={displayValue}
          disabled={disabled}
          onChange={(e) => setText(e.target.value)}
          placeholder={placeholder}
          aria-label="Message Twiggy"
          className="min-w-0 flex-1 bg-transparent px-1.5 py-2 text-sm text-stone-800 outline-none placeholder:text-stone-400 dark:text-stone-100 dark:placeholder:text-stone-500"
        />

        {text.trim() ? (
          <button
            type="submit"
            disabled={disabled}
            aria-label="Send message"
            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-violet-500 to-purple-600 text-white shadow-sm shadow-violet-500/30 transition hover:brightness-110 disabled:opacity-45"
          >
            <ArrowRight className="h-4 w-4" />
          </button>
        ) : (
          <VoiceButton listening={listening} disabled={disabled} language={language} onToggle={onToggleVoice} />
        )}
      </form>
    </div>
  );
}
