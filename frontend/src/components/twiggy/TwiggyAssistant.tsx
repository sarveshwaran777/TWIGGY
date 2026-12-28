"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Flame,
  Home,
  Languages,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Utensils,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { AgentStatus } from "@/components/twiggy/AgentStatus";
import { ChatInput } from "@/components/twiggy/ChatInput";
import { ChatMessages } from "@/components/twiggy/ChatMessages";
import { TwiggyOrb } from "@/components/twiggy/TwiggyOrb";
import { ErrorBanner } from "@/components/ui";
import { useTwiggy } from "@/hooks/useTwiggy";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { useAuth } from "@/lib/auth-context";

const BENTO_ACTIONS = [
  {
    title: "Veg & Budget",
    subtitle: "Top South Indian picks under ₹300",
    prompt: "Find veg South Indian dinner under 300",
    icon: Utensils,
    tint: "bg-violet-100 text-violet-700 dark:bg-violet-950/70 dark:text-violet-300",
  },
  {
    title: "Tamil & Tanglish",
    subtitle: "₹300க்கு குறைவான சைவ தோசை காட்டு",
    prompt: "₹300க்கு குறைவான சைவ தோசை காட்டு",
    icon: Sparkles,
    tint: "bg-fuchsia-100 text-fuchsia-700 dark:bg-fuchsia-950/70 dark:text-fuchsia-300",
  },
  {
    title: "Allergy Shield",
    subtitle: "Verkadalai illaama veg saapadu kaattu",
    prompt: "Verkadalai illaama veg saapadu kaattu",
    icon: ShieldCheck,
    tint: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-300",
  },
  {
    title: "Hindi Spice Guard",
    subtitle: "मुझे 300 रुपये के अंदर कम तीखा पनीर चाहिए",
    prompt: "मुझे 300 रुपये के अंदर कम तीखा पनीर चाहिए",
    icon: Flame,
    tint: "bg-indigo-100 text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300",
  },
];

export function TwiggyAssistant({ compact = false }: { compact?: boolean }) {
  const { token, profile } = useAuth();
  const twiggy = useTwiggy();
  const [heroInput, setHeroInput] = useState("");
  const [voiceStageOpen, setVoiceStageOpen] = useState(false);

  const voiceIn = useVoiceInput((transcript) => {
    setVoiceStageOpen(false);
    void twiggy.sendMessage(transcript);
  });

  const activeVisualState = voiceIn.listening ? "listening" : twiggy.statusState;
  const inVoiceView = voiceStageOpen || voiceIn.listening;
  const inChatView = twiggy.messages.length > 0 && !inVoiceView;
  const firstName = profile?.full_name?.trim().split(/\s+/)[0] || "Foodie";

  function toggleMic() {
    if (voiceIn.listening) {
      voiceIn.stop();
      return;
    }
    twiggy.voiceOut.stop();
    voiceIn.start(twiggy.language);
  }

  function enterVoiceMode() {
    setVoiceStageOpen(true);
    if (!voiceIn.listening && token) {
      twiggy.voiceOut.stop();
      voiceIn.start(twiggy.language);
    }
  }

  function exitVoiceMode() {
    if (voiceIn.listening) voiceIn.stop();
    setVoiceStageOpen(false);
  }

  return (
    <div
      className={`relative flex flex-col gap-3.5 overflow-hidden rounded-[2rem] border border-white/80 bg-gradient-to-b from-[#FAF8FF] via-[#F2EDFF] to-[#E9E0FF] p-4 shadow-[0_20px_60px_rgba(124,58,237,0.10)] sm:p-6 dark:border-violet-900/40 dark:from-[#120F1D] dark:via-[#17122B] dark:to-[#100C1E] ${
        compact ? "h-full" : ""
      }`}
    >
      {/* Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-3">
          {inVoiceView || inChatView ? (
            <button
              type="button"
              onClick={() => {
                if (inVoiceView) exitVoiceMode();
                else twiggy.resetConversation();
              }}
              aria-label="Back to home view"
              className="flex h-9 w-9 items-center justify-center rounded-full border border-white/90 bg-white/85 text-stone-700 shadow-sm backdrop-blur transition hover:bg-white dark:border-violet-900/50 dark:bg-stone-900/75 dark:text-stone-200"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
          ) : (
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-violet-600 to-purple-700 text-xs font-bold text-white shadow-sm">
              {firstName.slice(0, 1).toUpperCase()}
            </div>
          )}

          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold tracking-tight text-stone-900 sm:text-lg dark:text-stone-100">
                {inVoiceView ? "Voice Chat" : inChatView ? "Smart Chat" : "Twiggy JARVIS Assistant"}
              </h2>
              {profile && (
                <span className="hidden items-center gap-1 rounded-full bg-white/85 px-2 py-0.5 text-[10px] font-semibold text-violet-800 shadow-sm sm:inline-flex dark:bg-violet-950/60 dark:text-violet-200">
                  <ShieldCheck className="h-3 w-3 text-emerald-600" /> {profile.city} · {profile.diet.toUpperCase()}
                </span>
              )}
            </div>
            <p className="text-[11px] text-stone-500 dark:text-stone-400">
              {inVoiceView || inChatView
                ? "Twiggy JARVIS Assistant · English · தமிழ் · Tanglish · हिन्दी"
                : "English · தமிழ் · Tanglish · हिन्दी — voice & text ordering"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="inline-flex items-center overflow-hidden rounded-full border border-white/90 bg-white/80 text-[11px] shadow-sm backdrop-blur dark:border-violet-900/50 dark:bg-stone-900/70">
            <span className="border-r border-violet-100 px-2 py-1 text-violet-500 dark:border-violet-900/40">
              <Languages className="h-3.5 w-3.5" />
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
                    ? "bg-gradient-to-r from-violet-600 to-purple-600 text-white"
                    : "text-stone-600 hover:bg-violet-50 dark:text-stone-300 dark:hover:bg-violet-950/40"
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
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold shadow-sm transition ${
              twiggy.voiceEnabled
                ? "border-violet-200 bg-white/90 text-violet-700 dark:border-violet-800 dark:bg-violet-950/60 dark:text-violet-300"
                : "border-white/80 bg-white/70 text-stone-500 dark:border-stone-800 dark:bg-stone-900/60"
            }`}
          >
            {twiggy.voiceEnabled ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            {twiggy.voiceEnabled ? "Voice On" : "Muted"}
          </button>

          <button
            type="button"
            onClick={() => {
              exitVoiceMode();
              twiggy.resetConversation();
            }}
            aria-label="Reset Twiggy conversation"
            title="New chat"
            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-white/90 bg-white/85 text-stone-700 shadow-sm transition hover:bg-white dark:border-violet-900/50 dark:bg-stone-900/75 dark:text-stone-200"
          >
            <Plus className="h-4 w-4" />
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
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-violet-200/80 bg-white/80 px-4 py-3 text-xs text-stone-700 shadow-sm backdrop-blur dark:border-violet-900/50 dark:bg-stone-900/70 dark:text-stone-200">
          <span>Sign in or generate an eval token to activate Allergy Shield and approval-based ordering.</span>
          <Link
            href="/auth"
            className="inline-flex items-center rounded-full bg-gradient-to-r from-violet-600 to-purple-600 px-3.5 py-1.5 font-semibold text-white shadow-sm"
          >
            Sign In
          </Link>
        </div>
      )}

      {/* Screen 2: Immersive Voice Chat Mode */}
      {inVoiceView ? (
        <div className="relative flex min-h-[380px] flex-col items-center justify-between gap-6 py-6 text-center">
          <div className="text-xl font-bold tracking-tight text-stone-900 sm:text-2xl dark:text-stone-100">
            {voiceIn.listening
              ? "I'm Listening..."
              : twiggy.busy
              ? "Thinking..."
              : twiggy.voiceOut.speaking
              ? "Speaking..."
              : "Tap the Orb to Speak"}
          </div>

          <div className="my-2 flex items-center justify-center">
            <TwiggyOrb state={activeVisualState} size="xl" onClick={toggleMic} />
          </div>

          <div className="max-w-md px-4 text-sm leading-relaxed text-stone-700 dark:text-stone-200">
            {voiceIn.transcriptPreview ? (
              <span className="font-medium text-violet-800 dark:text-violet-200">&ldquo;{voiceIn.transcriptPreview}&rdquo;</span>
            ) : twiggy.messages.length > 0 ? (
              <span>{twiggy.messages[twiggy.messages.length - 1]?.voice_summary || twiggy.messages[twiggy.messages.length - 1]?.content}</span>
            ) : (
              <span>
                Hello 👋 Tell me what you want to eat, your budget, or allergies in English, Tamil, Tanglish, or Hindi.
              </span>
            )}
          </div>

          {/* Voice Mode Bottom Control Trio */}
          <div className="flex items-center gap-5 pt-2">
            <button
              type="button"
              onClick={exitVoiceMode}
              aria-label="Switch to text chat"
              className="flex h-12 w-12 items-center justify-center rounded-full border border-white/90 bg-white/80 text-stone-700 shadow-sm backdrop-blur transition hover:scale-105 dark:border-violet-900/50 dark:bg-stone-900/80 dark:text-stone-200"
            >
              <MessageSquare className="h-5 w-5" />
            </button>

            <button
              type="button"
              onClick={toggleMic}
              aria-label={voiceIn.listening ? "Stop voice input" : "Start voice command"}
              className={`flex h-16 w-16 items-center justify-center rounded-full text-white shadow-lg transition hover:scale-105 ${
                voiceIn.listening
                  ? "animate-pulse bg-gradient-to-br from-rose-500 to-fuchsia-600 shadow-rose-500/35"
                  : "bg-gradient-to-br from-violet-500 to-purple-700 shadow-violet-500/40"
              }`}
            >
              <Sparkles className="h-6 w-6" />
            </button>

            <button
              type="button"
              onClick={exitVoiceMode}
              aria-label="Close voice mode"
              className="flex h-12 w-12 items-center justify-center rounded-full border border-white/90 bg-white/80 text-stone-700 shadow-sm backdrop-blur transition hover:scale-105 dark:border-violet-900/50 dark:bg-stone-900/80 dark:text-stone-200"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>
      ) : inChatView ? (
        /* Screen 3: Smart Chat Conversation */
        <div className="flex flex-1 flex-col gap-3">
          <div className="rounded-3xl border border-white/80 bg-white/55 p-3.5 shadow-inner backdrop-blur-md sm:p-4 dark:border-violet-900/30 dark:bg-stone-950/40">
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

          <ChatInput
            disabled={!token || twiggy.busy}
            listening={voiceIn.listening}
            language={twiggy.language}
            transcriptPreview={voiceIn.transcriptPreview}
            onSend={(txt) => void twiggy.sendMessage(txt)}
            onToggleVoice={toggleMic}
          />
        </div>
      ) : (
        /* Screen 1: Hero Welcome Canvas + 2x2 Bento + Floating Dock */
        <div className="relative flex flex-col gap-5 pt-2">
          <div>
            <p className="text-sm font-medium text-stone-500 dark:text-stone-400">Hey, {firstName} 👋</p>
            <h3 className="mt-1 text-2xl font-bold tracking-tight text-stone-900 sm:text-3xl dark:text-stone-100">
              How can I help you order today?
            </h3>
          </div>

          {/* Inline Ask Input Pill */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!heroInput.trim() || !token || twiggy.busy) return;
              void twiggy.sendMessage(heroInput);
              setHeroInput("");
            }}
            className="flex items-center gap-2.5 rounded-full border border-white/95 bg-white/90 p-1.5 pl-2 shadow-[0_10px_30px_rgba(124,58,237,0.10)] backdrop-blur-xl dark:border-violet-900/50 dark:bg-stone-900/85"
          >
            <TwiggyOrb state={activeVisualState} size="xs" onClick={enterVoiceMode} />
            <input
              type="text"
              value={heroInput}
              disabled={!token || twiggy.busy}
              onChange={(e) => setHeroInput(e.target.value)}
              placeholder="Ask me anything about food, allergies, or menus..."
              aria-label="Ask Twiggy from welcome screen"
              className="min-w-0 flex-1 bg-transparent text-sm text-stone-800 outline-none placeholder:text-stone-400 dark:text-stone-100"
            />
            <button
              type="submit"
              disabled={!token || twiggy.busy || !heroInput.trim()}
              aria-label="Submit welcome question"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-violet-500 to-purple-600 text-white shadow-sm transition hover:brightness-110 disabled:opacity-45"
            >
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          {/* 2x2 Action Bento Cards */}
          <div className="grid gap-3 sm:grid-cols-2">
            {BENTO_ACTIONS.map((card) => {
              const Icon = card.icon;
              return (
                <button
                  key={card.title}
                  type="button"
                  disabled={!token || twiggy.busy}
                  onClick={() => void twiggy.sendMessage(card.prompt)}
                  className="group flex flex-col items-start gap-2 rounded-3xl border border-white/90 bg-white/80 p-4 text-left shadow-[0_8px_24px_rgba(109,40,217,0.06)] backdrop-blur-md transition hover:-translate-y-0.5 hover:bg-white hover:shadow-[0_14px_30px_rgba(109,40,217,0.12)] disabled:cursor-not-allowed disabled:opacity-65 dark:border-violet-900/40 dark:bg-stone-900/75 dark:hover:bg-stone-900"
                >
                  <span className={`inline-flex h-8 w-8 items-center justify-center rounded-xl ${card.tint}`}>
                    <Icon className="h-4 w-4" />
                  </span>
                  <div>
                    <div className="text-[13.5px] font-bold text-stone-900 dark:text-stone-100">{card.title}</div>
                    <div className="mt-0.5 text-[11.5px] leading-snug text-stone-500 dark:text-stone-400">
                      {card.subtitle}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center justify-center gap-2">
            {["View my cart", "Track my order"].map((q) => (
              <button
                key={q}
                type="button"
                disabled={!token || twiggy.busy}
                onClick={() => void twiggy.sendMessage(q)}
                className="rounded-full border border-white/90 bg-white/75 px-3.5 py-1.5 text-[11px] font-semibold text-stone-700 shadow-sm backdrop-blur transition hover:bg-white disabled:opacity-55 dark:border-violet-900/40 dark:bg-stone-900/70 dark:text-stone-200"
              >
                {q}
              </button>
            ))}
          </div>

          {/* Center Ambient Orb Stage (only full page view) */}
          {!compact && (
            <div className="flex justify-center pt-1">
              <TwiggyOrb state={activeVisualState} size="lg" onClick={enterVoiceMode} />
            </div>
          )}

          {/* Bottom Floating Dock + Composer Access */}
          <div className="flex flex-col gap-3">
            <div className="mx-auto flex w-full max-w-sm items-center justify-between rounded-full border border-white/90 bg-white/85 px-4 py-2 shadow-[0_12px_34px_rgba(109,40,217,0.12)] backdrop-blur-xl dark:border-violet-900/50 dark:bg-stone-900/85">
              <button
                type="button"
                onClick={twiggy.resetConversation}
                aria-label="Home assistant view"
                className="flex h-9 w-9 items-center justify-center rounded-full bg-violet-100 text-violet-700 dark:bg-violet-950/70 dark:text-violet-300"
              >
                <Home className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={!token || twiggy.busy}
                onClick={() => void twiggy.sendMessage("View my cart")}
                aria-label="Ask about cart"
                className="flex h-9 w-9 items-center justify-center rounded-full text-stone-500 transition hover:bg-violet-50 hover:text-violet-700 disabled:opacity-50 dark:text-stone-400"
              >
                <MessageSquare className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={enterVoiceMode}
                aria-label="Open Voice Chat"
                className="-my-2 flex h-12 w-12 items-center justify-center rounded-full bg-gradient-to-br from-violet-500 to-purple-600 text-white shadow-lg shadow-violet-500/35 transition hover:scale-105"
              >
                <Sparkles className="h-5 w-5" />
              </button>
              <Link
                href="/orders"
                aria-label="My Orders"
                className="flex h-9 w-9 items-center justify-center rounded-full text-stone-500 transition hover:bg-violet-50 hover:text-violet-700 dark:text-stone-400"
              >
                <ShoppingBag className="h-4 w-4" />
              </Link>
              <button
                type="button"
                onClick={twiggy.resetConversation}
                aria-label="Reset session"
                className="flex h-9 w-9 items-center justify-center rounded-full text-stone-500 transition hover:bg-violet-50 hover:text-violet-700 dark:text-stone-400"
              >
                <RefreshCw className="h-4 w-4" />
              </button>
            </div>

            <ChatInput
              disabled={!token || twiggy.busy}
              listening={voiceIn.listening}
              language={twiggy.language}
              transcriptPreview={voiceIn.transcriptPreview}
              onSend={(txt) => void twiggy.sendMessage(txt)}
              onToggleVoice={toggleMic}
            />
          </div>
        </div>
      )}
    </div>
  );
}
