"use client";

import React from "react";
import Link from "next/link";
import { Languages, RefreshCw, Volume2, VolumeX } from "lucide-react";
import { AgentStatus } from "@/components/twiggy/AgentStatus";
import { ChatInput } from "@/components/twiggy/ChatInput";
import { ChatMessages } from "@/components/twiggy/ChatMessages";
import { TwiggyOrb } from "@/components/twiggy/TwiggyOrb";
import { ErrorBanner } from "@/components/ui";
import { useTwiggy } from "@/hooks/useTwiggy";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { useAuth } from "@/lib/auth-context";

const QUICK_MULTILINGUAL_PROMPTS = [
  "Find veg South Indian dinner under 300",
  "₹300க்கு குறைவான சைவ தோசை காட்டு",
  "Verkadalai illaama veg saapadu kaattu",
  "मुझे 300 रुपये के अंदर कम तीखा पनीर चाहिए",
  "View my cart",
  "Track my order",
];

export function TwiggyAssistant({ compact = false }: { compact?: boolean }) {
  const { token, profile } = useAuth();
  const twiggy = useTwiggy();
  const voiceIn = useVoiceInput((transcript) => {
    void twiggy.sendMessage(transcript);
  });

  const activeVisualState = voiceIn.listening ? "listening" : twiggy.statusState;

  function toggleMic() {
    if (voiceIn.listening) {
      voiceIn.stop();
      return;
    }
    twiggy.voiceOut.stop();
    voiceIn.start(twiggy.language);
  }

  return (
    <div className={`flex flex-col gap-3 ${compact ? "h-full" : ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <TwiggyOrb state={activeVisualState} size={compact ? "sm" : "md"} onClick={toggleMic} />
          <div>
            <h2 className="font-bold text-base tracking-tight">Twiggy JARVIS Assistant</h2>
            <p className="text-[11px] text-stone-500 dark:text-stone-400">
              {profile
                ? `${profile.city} · ${profile.diet.toUpperCase()} · Allergy Shield Active`
                : "English · தமிழ் · Tanglish · हिन्दी Voice + Text"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="inline-flex items-center rounded-xl border border-stone-300 dark:border-stone-700 overflow-hidden text-[11px]">
            <span className="px-2 py-1 text-stone-400 border-r border-stone-200 dark:border-stone-800">
              <Languages className="w-3.5 h-3.5" />
            </span>
            {(
              [
                ["auto", "Auto"],
                ["en-IN", "EN"],
                ["ta-IN", "தமிழ்"],
                ["hi-IN", "हिन्दी"],
              ] as const
            ).map(([code, label]) => (
              <button
                key={code}
                type="button"
                onClick={() => twiggy.setLanguage(code)}
                className={`px-2 py-1 font-semibold transition ${
                  twiggy.language === code
                    ? "bg-purple-600 text-white"
                    : "hover:bg-stone-100 dark:hover:bg-stone-800"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => {
              if (twiggy.voiceEnabled) twiggy.voiceOut.stop();
              twiggy.setVoiceEnabled((v) => !v);
            }}
            aria-label="Toggle spoken voice response"
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-xl border text-[11px] font-semibold ${
              twiggy.voiceEnabled
                ? "border-purple-300 bg-purple-50 text-purple-700 dark:bg-purple-950/50 dark:border-purple-700 dark:text-purple-300"
                : "border-stone-300 dark:border-stone-700 text-stone-500"
            }`}
          >
            {twiggy.voiceEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
            {twiggy.voiceEnabled ? "Voice On" : "Muted"}
          </button>

          <button
            type="button"
            onClick={twiggy.resetConversation}
            aria-label="Reset Twiggy conversation"
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-xl border border-stone-300 dark:border-stone-700 text-[11px] font-semibold hover:bg-stone-100 dark:hover:bg-stone-800"
          >
            <RefreshCw className="w-3 h-3" /> Reset
          </button>
        </div>
      </div>

      <AgentStatus
        state={activeVisualState}
        label={voiceIn.listening ? "Listening for speech..." : twiggy.statusLabel}
        aiProvider={twiggy.providerInfo.ai_provider}
        modelName={twiggy.providerInfo.model}
        modelAvailable={twiggy.providerInfo.model_available}
        ollamaOnline={twiggy.providerInfo.ollama_available}
      />

      <ErrorBanner message={twiggy.error || voiceIn.voiceError} />

      {!token && (
        <div className="subtle-surface rounded-xl p-4 flex items-center justify-between gap-3 text-xs">
          <span>Sign in or generate an eval token to activate personalized Allergy Shield and approval-based ordering.</span>
          <Link href="/auth" className="px-3 py-1.5 rounded-lg bg-brand-500 text-white font-semibold shrink-0">
            Sign In
          </Link>
        </div>
      )}

      {twiggy.messages.length === 0 ? (
        <div className="card-surface rounded-2xl p-5 flex flex-col items-center text-center gap-3 min-h-[240px] justify-center">
          <TwiggyOrb state={activeVisualState} size="lg" onClick={toggleMic} />
          <div className="text-sm font-semibold">Ask Twiggy by voice or text</div>
          <p className="text-xs text-stone-500 max-w-md">
            Powered by Gemini / Qwen3 AI architecture with human-approved cart mutations, Allergy Shield, and live Tamil, Tanglish, Hindi & English support.
          </p>
          <div className="flex flex-wrap justify-center gap-1.5 max-w-xl">
            {QUICK_MULTILINGUAL_PROMPTS.map((q) => (
              <button
                key={q}
                type="button"
                disabled={!token || twiggy.busy}
                onClick={() => void twiggy.sendMessage(q)}
                className="px-2.5 py-1.5 rounded-xl subtle-surface hover:border-purple-400 text-[11px] font-medium text-left"
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="card-surface rounded-2xl p-3.5 flex flex-col gap-3 flex-1">
          <ChatMessages
            messages={twiggy.messages}
            busy={twiggy.busy}
            speakingId={twiggy.voiceOut.speakingId}
            onSpeak={twiggy.voiceOut.speak}
            onStopSpeak={twiggy.voiceOut.stop}
            onProposeAdd={(dishId) => void twiggy.sendMessage(`Add ${dishId} to cart`)}
            onConfirmProposal={(id) => void twiggy.decideProposal(id, "confirm")}
            onCancelProposal={(id) => void twiggy.decideProposal(id, "cancel")}
          />
        </div>
      )}

      <ChatInput
        disabled={!token || twiggy.busy}
        listening={voiceIn.listening}
        language={twiggy.language}
        transcriptPreview={voiceIn.transcriptPreview}
        onSend={(txt) => void twiggy.sendMessage(txt)}
        onToggleVoice={toggleMic}
      />
    </div>
  );
}
