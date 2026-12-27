"use client";

import React, { useEffect, useRef } from "react";
import { ShieldCheck, Square, Volume2 } from "lucide-react";
import { ApprovalCard } from "@/components/twiggy/ApprovalCard";
import { FoodCards } from "@/components/twiggy/FoodCards";
import type { TwiggyMessage } from "@/hooks/useTwiggy";

function renderFormattedText(text: string): React.ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={i} className="font-semibold text-stone-900 dark:text-stone-100">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={i} className="px-1 py-0.5 rounded bg-stone-200/80 dark:bg-stone-800 font-mono text-[11px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

export function ChatMessages({
  messages,
  busy,
  speakingId,
  onSpeak,
  onStopSpeak,
  onProposeAdd,
  onConfirmProposal,
  onCancelProposal,
}: {
  messages: TwiggyMessage[];
  busy: boolean;
  speakingId: string | null;
  onSpeak: (text: string, lang: string, msgId: string) => void;
  onStopSpeak: () => void;
  onProposeAdd: (dishId: string) => void;
  onConfirmProposal: (id: string) => void;
  onCancelProposal: (id: string) => void;
}) {
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  return (
    <div ref={scrollRef} className="flex-1 min-h-[260px] max-h-[55vh] overflow-y-auto flex flex-col gap-3 pr-1">
      {messages.map((msg) => (
        <div key={msg.id} className={`flex flex-col gap-2 ${msg.role === "user" ? "items-end" : "items-start"}`}>
          <div
            className={`max-w-2xl rounded-2xl px-4 py-3 text-sm whitespace-pre-line ${
              msg.role === "user" ? "bg-brand-500 text-white" : "subtle-surface"
            }`}
          >
            {msg.streaming && !msg.content ? (
              <div className="flex items-center gap-2 text-xs text-stone-500">
                <span className="w-2 h-2 rounded-full bg-purple-500 animate-ping" />
                <span>Thinking...</span>
              </div>
            ) : (
              <div>
                {renderFormattedText(msg.content)}
                {msg.streaming && <span className="inline-block ml-1 w-1.5 h-3.5 bg-purple-500 animate-pulse align-middle" />}
              </div>
            )}

            {msg.role === "assistant" && !msg.streaming && (
              <div className="mt-2 pt-2 border-t border-stone-200/70 dark:border-stone-800/70 flex flex-wrap items-center justify-between gap-2 text-[11px] text-stone-500">
                <div className="flex items-center gap-2">
                  <span className="px-1.5 py-0.5 rounded bg-stone-200/70 dark:bg-stone-800 font-semibold">
                    {msg.language || "en-IN"}
                  </span>
                  {msg.latency_ms !== undefined && (
                    <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-300 font-medium">
                      <ShieldCheck className="w-3 h-3" /> {msg.latency_ms} ms
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() =>
                    speakingId === msg.id
                      ? onStopSpeak()
                      : onSpeak(msg.voice_summary || msg.content, msg.language || "en-IN", msg.id)
                  }
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border border-stone-300 dark:border-stone-700 hover:border-purple-400 font-semibold"
                >
                  {speakingId === msg.id ? (
                    <>
                      <Square className="w-3 h-3 text-rose-500" /> Stop
                    </>
                  ) : (
                    <>
                      <Volume2 className="w-3 h-3 text-purple-600" /> Speak
                    </>
                  )}
                </button>
              </div>
            )}
          </div>

          {msg.recommendations && msg.recommendations.length > 0 && (
            <FoodCards
              items={msg.recommendations}
              disabled={busy}
              onProposeAdd={onProposeAdd}
            />
          )}

          {msg.pending_actions &&
            msg.pending_actions.map((prop) => (
              <ApprovalCard
                key={prop.proposal_id}
                proposal={prop}
                disabled={busy}
                onConfirm={onConfirmProposal}
                onCancel={onCancelProposal}
              />
            ))}
        </div>
      ))}
    </div>
  );
}
