"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  CheckCheck,
  Copy,
  ReceiptText,
  Square,
  ThumbsDown,
  ThumbsUp,
  Volume2,
} from "lucide-react";
import { ApprovalCard } from "@/components/twiggy/ApprovalCard";
import { FoodCards } from "@/components/twiggy/FoodCards";
import { TwiggyOrb } from "@/components/twiggy/TwiggyOrb";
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
        <code key={i} className="rounded bg-violet-100/80 px-1 py-0.5 font-mono text-[11px] text-violet-900 dark:bg-violet-950/60 dark:text-violet-200">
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
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [votes, setVotes] = useState<Record<string, "up" | "down">>({});

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  function handleCopy(msgId: string, content: string) {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      void navigator.clipboard.writeText(content);
    }
    setCopiedId(msgId);
    setTimeout(() => setCopiedId((cur) => (cur === msgId ? null : cur)), 1600);
  }

  return (
    <div ref={scrollRef} className="flex max-h-[54vh] min-h-[280px] flex-1 flex-col gap-4 overflow-y-auto pr-1">
      {messages.map((msg) => (
        <div
          key={msg.id}
          className={`flex flex-col gap-2.5 ${msg.role === "user" ? "items-end" : "items-start"}`}
        >
          <div className={`flex max-w-full gap-2.5 ${msg.role === "user" ? "justify-end" : "items-start"}`}>
            {msg.role === "assistant" && (
              <div className="mt-1 shrink-0">
                <TwiggyOrb state={msg.streaming ? "thinking" : "idle"} size="xs" />
              </div>
            )}

            <div
              className={`max-w-2xl px-4 py-3 text-sm leading-relaxed ${
                msg.role === "user"
                  ? "rounded-[22px] rounded-br-md bg-gradient-to-br from-[#8B5CF6] to-[#6D28D9] text-white shadow-[0_6px_22px_rgba(124,58,237,0.28)]"
                  : "rounded-[22px] rounded-tl-md border border-white/90 bg-white/95 text-stone-800 shadow-[0_6px_24px_rgba(109,40,217,0.06)] dark:border-violet-900/40 dark:bg-stone-900/85 dark:text-stone-100"
              }`}
            >
              {msg.streaming && !msg.content ? (
                <div className="flex items-center gap-2 text-xs text-violet-600 dark:text-violet-300">
                  <span className="h-2 w-2 animate-ping rounded-full bg-violet-500" />
                  <span>Thinking...</span>
                </div>
              ) : (
                <div className="whitespace-pre-line">
                  {renderFormattedText(msg.content)}
                  {msg.streaming && (
                    <span className="ml-1 inline-block h-3.5 w-1.5 animate-pulse bg-violet-500 align-middle" />
                  )}
                </div>
              )}

              {msg.role === "user" && (
                <div className="mt-1 flex items-center justify-end gap-1 text-[10px] text-white/75">
                  <span>Just now</span>
                  <CheckCheck className="h-3 w-3" />
                </div>
              )}

              {msg.role === "assistant" && !msg.streaming && (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-violet-100/80 pt-2 text-[11px] text-stone-500 dark:border-violet-900/30 dark:text-stone-400">
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => handleCopy(msg.id, msg.content)}
                      aria-label="Copy response"
                      className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-stone-500 transition hover:bg-violet-50 hover:text-violet-700 dark:hover:bg-violet-950/60"
                    >
                      {copiedId === msg.id ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => setVotes((prev) => ({ ...prev, [msg.id]: "up" }))}
                      aria-label="Helpful response"
                      className={`inline-flex h-7 w-7 items-center justify-center rounded-lg transition hover:bg-violet-50 ${
                        votes[msg.id] === "up" ? "bg-violet-100 text-violet-700" : "text-stone-500"
                      }`}
                    >
                      <ThumbsUp className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setVotes((prev) => ({ ...prev, [msg.id]: "down" }))}
                      aria-label="Not helpful response"
                      className={`inline-flex h-7 w-7 items-center justify-center rounded-lg transition hover:bg-violet-50 ${
                        votes[msg.id] === "down" ? "bg-rose-100 text-rose-600" : "text-stone-500"
                      }`}
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        speakingId === msg.id
                          ? onStopSpeak()
                          : onSpeak(msg.voice_summary || msg.content, msg.language || "en-IN", msg.id)
                      }
                      aria-label={speakingId === msg.id ? "Stop voice" : "Speak response"}
                      className="inline-flex items-center gap-1 rounded-lg px-2 py-1 font-semibold text-violet-700 transition hover:bg-violet-50 dark:text-violet-300 dark:hover:bg-violet-950/50"
                    >
                      {speakingId === msg.id ? (
                        <>
                          <Square className="h-3 w-3 text-rose-500" /> Stop
                        </>
                      ) : (
                        <>
                          <Volume2 className="h-3.5 w-3.5" /> Speak
                        </>
                      )}
                    </button>
                  </div>

                  <div className="flex items-center gap-1.5 text-[10px]">
                    <span className="rounded-full bg-violet-50 px-2 py-0.5 font-semibold text-violet-700 dark:bg-violet-950/60 dark:text-violet-300">
                      {msg.language || "en-IN"}
                    </span>
                    {msg.latency_ms !== undefined && (
                      <span className="font-medium text-emerald-700 dark:text-emerald-300">{msg.latency_ms} ms</span>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          {msg.role === "assistant" &&
            msg.checkout_preview &&
            !(msg.pending_actions || []).some((p) => p.action === "place_order") && (
              <div className="ml-0 w-full max-w-xl rounded-2xl border border-violet-200/80 bg-white/95 p-4 text-xs shadow-sm sm:ml-[42px] dark:border-violet-900/40 dark:bg-stone-900/85">
                <div className="flex items-center justify-between gap-2 border-b border-dashed border-violet-200 pb-2.5 dark:border-violet-900/40">
                  <span className="flex items-center gap-2 text-sm font-bold">
                    <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-violet-100 text-violet-700 dark:bg-violet-950/60 dark:text-violet-300">
                      <ReceiptText className="h-3.5 w-3.5" />
                    </span>
                    Order Preview · {msg.checkout_preview.restaurant_name}
                  </span>
                  <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-bold text-amber-700 dark:bg-amber-950/60 dark:text-amber-300">
                    NOT PLACED
                  </span>
                </div>
                <ul className="mt-2.5 flex flex-col gap-1.5 text-stone-700 dark:text-stone-300">
                  {(msg.checkout_preview.items || []).map((item, idx) => (
                    <li key={`${item.dish_id}-${idx}`} className="flex justify-between gap-2">
                      <span>
                        <span className="mr-1.5 font-semibold text-stone-400">{item.quantity}×</span>
                        {item.dish_name}
                      </span>
                      <span className="font-semibold tabular-nums">₹{item.line_total}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-2.5 flex justify-between gap-2 border-t border-violet-100 pt-2 text-sm font-bold dark:border-violet-900/40">
                  <span>Total payable · ETA {msg.checkout_preview.eta_minutes} min</span>
                  <span className="tabular-nums">₹{msg.checkout_preview.total_amount}</span>
                </div>
              </div>
            )}

          {msg.recommendations && msg.recommendations.length > 0 && (
            <div className="ml-0 sm:ml-[42px]">
              <FoodCards items={msg.recommendations} disabled={busy} onProposeAdd={onProposeAdd} />
            </div>
          )}

          {msg.pending_actions &&
            msg.pending_actions.map((prop) => (
              <div key={prop.proposal_id} className="ml-0 w-full max-w-xl sm:ml-[42px]">
                <ApprovalCard
                  proposal={prop}
                  disabled={busy}
                  onConfirm={onConfirmProposal}
                  onCancel={onCancelProposal}
                />
              </div>
            ))}
        </div>
      ))}
    </div>
  );
}
