"use client";

import React, { useState } from "react";
import { Send } from "lucide-react";
import { VoiceButton } from "@/components/twiggy/VoiceButton";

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
  const displayValue = listening && transcriptPreview ? transcriptPreview : text;

  const placeholder =
    language === "ta-IN"
      ? "தமிழ் அல்லது Tanglish-ல் கேளுங்கள்: '300 ரூபாய்க்குள் சைவ தோசை காட்டு'..."
      : language === "hi-IN"
      ? "बोलें या लिखें: 'मुझे 300 रुपये के अंदर कम तीखा पनीर चाहिए'..."
      : "Speak or type (English / தமிழ் / Tanglish / हिन्दी)...";

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!text.trim() || disabled) return;
        onSend(text);
        setText("");
      }}
      className="flex gap-2 items-center"
    >
      <VoiceButton listening={listening} disabled={disabled} language={language} onToggle={onToggleVoice} />
      <input
        type="text"
        value={displayValue}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        placeholder={placeholder}
        className="flex-1 rounded-xl card-surface px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500"
      />
      <button
        type="submit"
        disabled={disabled || !text.trim()}
        className="px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5 transition shrink-0"
      >
        <Send className="w-3.5 h-3.5" />
        Send
      </button>
    </form>
  );
}
