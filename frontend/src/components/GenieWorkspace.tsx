"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Bot,
  Check,
  ChevronDown,
  Clock,
  Languages,
  MessageSquarePlus,
  Mic,
  MicOff,
  Plus,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  Wrench,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DietBadge, ErrorBanner, SafetyBadge } from "@/components/ui";
import { API_URL, apiFetch, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface ToolTrace {
  agent: string;
  tool: string;
  status: string;
  latency_ms: number;
  input_summary: Record<string, unknown>;
  output_summary: Record<string, unknown>;
}

interface Recommendation {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  price: number;
  delivery_fee: number;
  estimated_total: number;
  eta_minutes: number;
  rating: number;
  safety_status: string;
  score: number;
  score_breakdown: Record<string, number>;
  reason: string;
}

interface OrderPreviewPayload {
  confirmation_id: string;
  restaurant_name: string;
  total_amount: number;
  eta_minutes: number;
  requires_high_value_ack: boolean;
  safety_status: string;
  disclaimer: string;
}

interface SpeechRecognitionResultItem {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal?: boolean;
  0: SpeechRecognitionResultItem;
}

interface SpeechRecognitionEventLike {
  results: {
    length: number;
    [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
  status_label?: string;
  requirements?: string[];
  language?: "en" | "hi";
  voice_summary?: string;
  safety_disclosures?: string[];
  latency_ms?: number;
  tool_traces?: ToolTrace[];
  recommendations?: Recommendation[];
  order_preview?: OrderPreviewPayload | null;
  placed_order?: { id: string; status: string; restaurant_name: string; total_amount: number } | null;
  clarifying_question?: string | null;
  blocked_reason?: string | null;
}

function renderRichText(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={i} className="font-semibold text-stone-900 dark:text-stone-100">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={i} className="px-1 py-0.5 rounded bg-stone-200/80 dark:bg-stone-800 font-mono text-[12px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

interface SessionListItem {
  id: string;
  title: string;
  updated_at: string;
}

const SAMPLE_PROMPTS = [
  "Hi Genie, find top-rated veg South Indian dinner under 350",
  "मुझे 300 रुपये के अंदर कम तीखा शाकाहारी पनीर चाहिए",
  "Mujhe bina moongfali ka veg khana 30 minute mein dikhao",
  "Compare top 2",
  "Why did you pick option 1?",
  "Add option 1",
];

export function GenieWorkspace({ initialSessionId }: { initialSessionId?: string }) {
  const { token, profile, refreshCart, notify } = useAuth();
  const [sessionId, setSessionId] = useState<string | undefined>(initialSessionId);
  const [sessions, setSessions] = useState<SessionListItem[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [highValueAckMap, setHighValueAckMap] = useState<Record<string, boolean>>({});
  const [expandedTrace, setExpandedTrace] = useState<Record<string, boolean>>({});
  const [langMode, setLangMode] = useState<"auto" | "en" | "hi">("auto");
  const [voiceReplyEnabled, setVoiceReplyEnabled] = useState(true);
  const [listening, setListening] = useState(false);
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const feedRef = useRef<HTMLDivElement | null>(null);

  async function loadSessions() {
    if (!token) return;
    try {
      const list = await apiFetch<SessionListItem[]>("/api/genie/sessions");
      setSessions(list);
    } catch {
      // ignore
    }
  }

  async function loadSessionDetail(sid: string) {
    if (!token) return;
    try {
      const detail = await apiFetch<{
        id: string;
        events: Array<{
          id: string;
          role: "user" | "assistant";
          content: string;
          structured_payload?: Record<string, unknown>;
        }>;
      }>(`/api/genie/sessions/${sid}`);
      setSessionId(detail.id);
      setMessages(
        detail.events.map((ev) => {
          const sp = ev.structured_payload || {};
          return {
            id: ev.id,
            role: ev.role,
            content: ev.content,
            language: (sp.language as "en" | "hi" | undefined) || "en",
            voice_summary: sp.voice_summary as string | undefined,
            safety_disclosures: sp.safety_disclosures as string[] | undefined,
            tool_traces: sp.tool_traces as ToolTrace[] | undefined,
            recommendations: sp.recommendations as Recommendation[] | undefined,
            order_preview: sp.order_preview as OrderPreviewPayload | undefined,
            placed_order: sp.placed_order as ChatMessage["placed_order"],
            clarifying_question: sp.clarifying_question as string | undefined,
            blocked_reason: sp.blocked_reason as string | undefined,
          };
        })
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load session");
    }
  }

  function stopSpeaking() {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingId(null);
  }

  function speakText(text: string, lang: "en" | "hi" = "en", msgId?: string) {
    if (!text.trim()) return;
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = lang === "hi" ? "hi-IN" : "en-IN";
      utter.rate = 1.05;
      const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
      if (voices.length > 0) {
        const prefix = lang === "hi" ? "hi" : "en-in";
        const matched =
          voices.find((v) => v.lang.toLowerCase().startsWith(prefix)) ||
          voices.find((v) => v.lang.toLowerCase().startsWith(lang));
        if (matched) utter.voice = matched;
      }
      utter.onend = () => setSpeakingId(null);
      utter.onerror = () => setSpeakingId(null);
      setSpeakingId(msgId || "live");
      window.speechSynthesis.speak(utter);
    } catch {
      setSpeakingId(null);
    }
  }

  useEffect(() => {
    loadSessions();
    if (initialSessionId && token) {
      loadSessionDetail(initialSessionId);
    }
  }, [token, initialSessionId]);

  useEffect(() => {
    if (feedRef.current) {
      feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }
  }, [messages]);

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  function startVoiceInput() {
    if (!token || sending) return;
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    if (typeof window === "undefined") return;
    const win = window as unknown as {
      SpeechRecognition?: SpeechRecognitionCtor;
      webkitSpeechRecognition?: SpeechRecognitionCtor;
    };
    const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Ctor) {
      notify("Browser voice recognition requires Chrome, Edge, or Safari; type your English/Hindi request below.", "info");
      return;
    }
    stopSpeaking();
    const rec = new Ctor();
    rec.lang = langMode === "hi" ? "hi-IN" : "en-IN";
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.continuous = false;
    let latestTranscript = "";
    let submitted = false;
    rec.onresult = (ev) => {
      const idx = ev.results.length - 1;
      const item = ev.results[idx];
      if (!item || !item[0]) return;
      latestTranscript = item[0].transcript.trim();
      setInput(latestTranscript);
      if (item.isFinal && latestTranscript && !submitted) {
        submitted = true;
        setListening(false);
        rec.stop();
        void sendChat(latestTranscript);
      }
    };
    rec.onerror = () => {
      setListening(false);
      notify("Microphone capture stopped or permission denied.", "error");
    };
    rec.onend = () => {
      setListening(false);
      if (latestTranscript && !submitted) {
        submitted = true;
        void sendChat(latestTranscript);
      }
    };
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  }

  async function sendChat(text: string, confirmOpts?: { confirmation_id: string; approved: boolean; high_value_approved: boolean }) {
    if (!token) {
      notify("Please sign in or generate an eval token first.", "error");
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;

    stopSpeaking();
    setError(null);
    setSending(true);
    const tempUserId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: tempUserId, role: "user", content: trimmed },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        streaming: true,
        status_label: langMode === "hi" ? "अनुरोध और एलर्जी सुरक्षा जाँच रहा हूँ..." : "Understanding your request & checking Allergy Shield...",
        language: langMode === "hi" ? "hi" : "en",
      },
    ]);
    setInput("");

    type ChatPayload = {
      session_id: string;
      language?: "en" | "hi";
      reply: string;
      voice_summary?: string;
      safety_disclosures?: string[];
      latency_ms?: number;
      intent?: { requirements_summary?: string[] };
      tool_traces: ToolTrace[];
      recommendations: Recommendation[];
      order_preview: OrderPreviewPayload | null;
      placed_order: ChatMessage["placed_order"];
      clarifying_question: string | null;
      blocked_reason: string | null;
    };

    try {
      let res: ChatPayload | null = null;
      let spokenEarly = false;
      const authToken = token || getStoredToken();
      const bodyPayload = {
        message: trimmed,
        session_id: sessionId,
        confirmation_id: confirmOpts?.confirmation_id,
        approved: confirmOpts?.approved || false,
        high_value_approved: confirmOpts?.high_value_approved || false,
        preferred_language: langMode,
      };

      const updateAssistant = (patch: Partial<ChatMessage>) => {
        setMessages((prev) => prev.map((m) => (m.id === assistantMsgId ? { ...m, ...patch } : m)));
      };

      const streamRes = await fetch(`${API_URL}/api/genie/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
        },
        body: JSON.stringify(bodyPayload),
      });

      if (streamRes.ok && streamRes.body && typeof streamRes.body.getReader === "function") {
        const reader = streamRes.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let streamedText = "";
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() || "";
          for (const frame of frames) {
            const eventMatch = frame.match(/^event:\s*(.+)$/m);
            const dataMatch = frame.match(/^data:\s*(.+)$/m);
            if (!eventMatch || !dataMatch) continue;
            const evName = eventMatch[1].trim();
            const parsed = JSON.parse(dataMatch[1]);
            if (evName === "status" && parsed.text) {
              updateAssistant({ status_label: String(parsed.text) });
            } else if (evName === "requirements") {
              updateAssistant({
                language: (parsed.language as "en" | "hi") || "en",
                requirements: (parsed.requirements as string[]) || [],
                status_label: parsed.language === "hi" ? "सुरक्षित मेन्यू और कीमत देख रहा हूँ..." : "Searching safe menus & optimizing ETA/price...",
              });
            } else if (evName === "voice_chunk" && voiceReplyEnabled && parsed.text && !spokenEarly) {
              spokenEarly = true;
              speakText(parsed.text, (parsed.language as "en" | "hi") || "en", assistantMsgId);
            } else if (evName === "token" && parsed.delta) {
              streamedText += String(parsed.delta);
              updateAssistant({ content: streamedText, status_label: undefined });
            } else if (evName === "final") {
              res = parsed as ChatPayload;
            }
          }
        }
      }

      if (!res) {
        res = await apiFetch<ChatPayload>("/api/genie/chat", {
          method: "POST",
          body: bodyPayload,
        });
      }

      const resolvedLang = res.language || (langMode === "hi" ? "hi" : "en");
      if (voiceReplyEnabled && !spokenEarly) {
        speakText(res.voice_summary || res.reply, resolvedLang, assistantMsgId);
      }

      setSessionId(res.session_id);
      updateAssistant({
        content: res.reply,
        streaming: false,
        status_label: undefined,
        requirements: res.intent?.requirements_summary || undefined,
        language: resolvedLang,
        voice_summary: res.voice_summary,
        safety_disclosures: res.safety_disclosures,
        latency_ms: res.latency_ms,
        tool_traces: res.tool_traces,
        recommendations: res.recommendations,
        order_preview: res.order_preview,
        placed_order: res.placed_order,
        clarifying_question: res.clarifying_question,
        blocked_reason: res.blocked_reason,
      });
      await Promise.all([refreshCart(), loadSessions()]);
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.id !== assistantMsgId));
      setError(e instanceof Error ? e.message : "Genie request failed");
    } finally {
      setSending(false);
    }
  }

  async function quickAddDish(dishId: string, dishName: string) {
    try {
      await apiFetch("/api/cart/items", { method: "POST", body: { dish_id: dishId, quantity: 1 } });
      await refreshCart();
      notify(`Added ${dishName} to cart.`, "success");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Safety or cart error", "error");
    }
  }

  function startNewConversation() {
    setSessionId(undefined);
    setMessages([]);
    setError(null);
  }

  return (
    <AppShell showRightCart={true}>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-brand-500" />
              Twiggy Genie AI Workspace
            </h1>
            <p className="text-xs text-stone-500 dark:text-stone-400">
              {profile
                ? `Active Safety Guardrails: ${profile.city} · ${profile.diet.toUpperCase()} · Allergens: ${
                    profile.allergens.length ? profile.allergens.join(", ") : "None"
                  }`
                : "Sign in to activate personalized safety guardrails and live cart synchronization."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center rounded-xl border border-stone-300 dark:border-stone-700 overflow-hidden text-xs">
              <span className="px-2 py-1.5 text-stone-400 flex items-center gap-1 border-r border-stone-200 dark:border-stone-800">
                <Languages className="w-3.5 h-3.5" />
              </span>
              {(
                [
                  ["auto", "Auto"],
                  ["en", "EN"],
                  ["hi", "हिन्दी"],
                ] as const
              ).map(([code, label]) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => setLangMode(code)}
                  className={`px-2.5 py-1.5 font-semibold transition ${
                    langMode === code
                      ? "bg-brand-500 text-white"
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
                if (voiceReplyEnabled) stopSpeaking();
                setVoiceReplyEnabled((v) => !v);
              }}
              aria-label="Toggle voice response"
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold transition ${
                voiceReplyEnabled
                  ? "border-brand-300 bg-brand-50 text-brand-700 dark:bg-brand-950/50 dark:border-brand-700 dark:text-brand-300"
                  : "border-stone-300 dark:border-stone-700 text-stone-500"
              }`}
            >
              {voiceReplyEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
              {voiceReplyEnabled ? "Voice On" : "Muted"}
            </button>
            <button
              type="button"
              onClick={startNewConversation}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-stone-300 dark:border-stone-700 text-xs font-semibold hover:bg-stone-100 dark:hover:bg-stone-800 transition"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" /> New Chat
            </button>
          </div>
        </div>

        {sessions.length > 0 && (
          <div className="flex items-center gap-2 overflow-x-auto pb-1">
            <span className="text-[11px] font-semibold text-stone-400 shrink-0">Recent:</span>
            {sessions.slice(0, 6).map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => loadSessionDetail(s.id)}
                className={`px-2.5 py-1 rounded-lg text-xs truncate max-w-[180px] border transition ${
                  sessionId === s.id
                    ? "bg-brand-50 border-brand-300 text-brand-700 dark:bg-brand-950/50 dark:border-brand-700 dark:text-brand-300"
                    : "card-surface hover:border-brand-300"
                }`}
              >
                {s.title}
              </button>
            ))}
          </div>
        )}

        <ErrorBanner message={error} />

        {!token && (
          <div className="card-surface rounded-2xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h2 className="font-semibold text-sm">Authentication Required for Genie Ordering</h2>
              <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
                Sign in or create an instant Evaluation Sandbox Token to test multi-turn ordering, Allergy Shield, and MCP sync.
              </p>
            </div>
            <Link
              href="/auth"
              className="px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold shrink-0 text-center"
            >
              Sign In / Get Token
            </Link>
          </div>
        )}

        {/* Conversation Feed */}
        <div
          ref={feedRef}
          className="card-surface rounded-2xl p-4 sm:p-5 min-h-[420px] max-h-[65vh] overflow-y-auto flex flex-col gap-4"
        >
          {messages.length === 0 ? (
            <div className="flex flex-col items-center justify-center flex-1 text-center py-8 gap-4">
              <div className="w-12 h-12 rounded-2xl bg-brand-50 dark:bg-brand-950/60 text-brand-600 flex items-center justify-center">
                <Bot className="w-6 h-6" />
              </div>
              <div>
                <h2 className="font-semibold text-base">What are you craving today?</h2>
                <p className="text-xs text-stone-500 dark:text-stone-400 mt-1 max-w-md">
                  Try multi-turn natural language requests, dietary & allergen constraints, or prompt-injection resilience tests.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2 max-w-xl">
                {SAMPLE_PROMPTS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    disabled={!token || sending}
                    onClick={() => sendChat(p)}
                    className="px-3 py-1.5 rounded-xl subtle-surface hover:border-brand-400 text-xs font-medium transition text-left"
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div key={msg.id} className={`flex flex-col gap-2.5 ${msg.role === "user" ? "items-end" : "items-start"}`}>
                <div
                  className={`max-w-2xl rounded-2xl px-4 py-3 text-sm whitespace-pre-line ${
                    msg.role === "user"
                      ? "bg-brand-500 text-white"
                      : "subtle-surface"
                  }`}
                >
                  {msg.role === "assistant" && msg.requirements && msg.requirements.length > 0 && (
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {msg.requirements.map((reqTag) => (
                        <span
                          key={reqTag}
                          className="px-2 py-0.5 rounded-full bg-brand-50 dark:bg-brand-950/60 border border-brand-200 dark:border-brand-800 text-[10px] font-semibold text-brand-700 dark:text-brand-300"
                        >
                          {reqTag}
                        </span>
                      ))}
                    </div>
                  )}
                  {msg.streaming && !msg.content ? (
                    <div className="flex items-center gap-2 text-xs text-stone-500 dark:text-stone-400">
                      <span className="inline-block w-2 h-2 rounded-full bg-brand-500 animate-ping" />
                      <span>{msg.status_label || "Thinking..."}</span>
                    </div>
                  ) : (
                    <div>
                      {renderRichText(msg.content)}
                      {msg.streaming && <span className="inline-block ml-1 w-1.5 h-3.5 bg-brand-500 animate-pulse align-middle" />}
                    </div>
                  )}
                  {msg.role === "assistant" && !msg.streaming && (
                    <div className="mt-2 pt-2 border-t border-stone-200/70 dark:border-stone-800/70 flex flex-wrap items-center justify-between gap-2 text-[11px] text-stone-500">
                      <div className="flex items-center gap-2">
                        <span className="px-1.5 py-0.5 rounded bg-stone-200/70 dark:bg-stone-800 font-semibold uppercase">
                          {msg.language || "en"}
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
                            ? stopSpeaking()
                            : speakText(msg.voice_summary || msg.content, msg.language || "en", msg.id)
                        }
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border border-stone-300 dark:border-stone-700 hover:border-brand-400 font-semibold"
                      >
                        {speakingId === msg.id ? (
                          <>
                            <Square className="w-3 h-3 text-rose-500" /> Stop Voice
                          </>
                        ) : (
                          <>
                            <Volume2 className="w-3 h-3 text-brand-500" /> Speak ({msg.language === "hi" ? "हिन्दी" : "EN"})
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>

                {msg.blocked_reason && (
                  <div className="max-w-2xl rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/50 px-3 py-2 text-xs text-red-800 dark:text-red-200 flex items-center gap-2">
                    <ShieldAlert className="w-4 h-4 shrink-0" />
                    <span>Safety Gateway: {msg.blocked_reason}</span>
                  </div>
                )}

                {msg.tool_traces && msg.tool_traces.length > 0 && (
                  <div className="max-w-2xl w-full">
                    <button
                      type="button"
                      onClick={() => setExpandedTrace((p) => ({ ...p, [msg.id]: !p[msg.id] }))}
                      className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-stone-500 hover:text-brand-600"
                    >
                      <Wrench className="w-3 h-3" />
                      {msg.tool_traces.length} agent/tool execution step(s)
                      <ChevronDown className="w-3 h-3" />
                    </button>
                    {expandedTrace[msg.id] && (
                      <div className="mt-2 rounded-xl border border-stone-200 dark:border-stone-800 p-3 text-[11px] flex flex-col gap-1.5 bg-white dark:bg-stone-950">
                        {msg.tool_traces.map((tr, i) => (
                          <div key={i} className="flex items-center justify-between gap-2 border-b last:border-0 border-stone-100 dark:border-stone-900 pb-1">
                            <div>
                              <span className="font-bold text-brand-600">{tr.agent}</span>
                              {" → "}
                              <code className="font-mono">{tr.tool}</code>
                            </div>
                            <span className="text-stone-400">
                              {tr.status} · {tr.latency_ms}ms
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {msg.recommendations && msg.recommendations.length > 0 && (
                  <div className="grid sm:grid-cols-2 gap-3 max-w-2xl w-full">
                    {msg.recommendations.slice(0, 4).map((rec) => (
                      <div key={rec.dish_id} className="card-surface rounded-xl p-3.5 flex flex-col justify-between gap-2.5 text-xs">
                        <div>
                          <div className="flex items-start justify-between gap-2">
                            <div className="font-bold text-sm">{rec.dish_name}</div>
                            <SafetyBadge status={rec.safety_status} />
                          </div>
                          <div className="text-stone-500 dark:text-stone-400 mt-0.5">
                            {rec.restaurant_name} · {rec.cuisine}
                          </div>
                          <div className="flex items-center gap-3 mt-2">
                            <DietBadge vegType={rec.veg_type} jain={rec.jain_friendly} />
                            <span className="flex items-center gap-1 text-stone-500">
                              <Clock className="w-3 h-3" /> {rec.eta_minutes}m
                            </span>
                            <span className="font-semibold text-brand-600">Score {rec.score}</span>
                          </div>
                          <div className="text-[11px] text-stone-500 dark:text-stone-400 mt-2">{rec.reason}</div>
                        </div>
                        <div className="flex items-center justify-between pt-2 border-t border-stone-100 dark:border-stone-800">
                          <div>
                            <span className="font-bold text-sm">₹{rec.price}</span>
                            <span className="text-[10px] text-stone-400 ml-1">(Est. ₹{rec.estimated_total})</span>
                          </div>
                          <button
                            type="button"
                            onClick={() => quickAddDish(rec.dish_id, rec.dish_name)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-brand-500 hover:bg-brand-600 text-white font-semibold"
                          >
                            <Plus className="w-3 h-3" /> Add
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {msg.order_preview && (
                  <div className="max-w-2xl w-full card-surface rounded-xl p-4 border-2 border-brand-300 dark:border-brand-700 text-xs flex flex-col gap-2.5">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-sm">Order Preview Ready ({msg.order_preview.confirmation_id})</span>
                      <SafetyBadge status={msg.order_preview.safety_status} />
                    </div>
                    <div>
                      {msg.order_preview.restaurant_name} · Total <strong>₹{msg.order_preview.total_amount}</strong> · ETA{" "}
                      {msg.order_preview.eta_minutes} min
                    </div>
                    <div className="text-amber-700 dark:text-amber-300 flex items-start gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{msg.order_preview.disclaimer}</span>
                    </div>
                    {msg.order_preview.requires_high_value_ack && (
                      <label className="flex items-center gap-2 font-semibold text-rose-700 dark:text-rose-300">
                        <input
                          type="checkbox"
                          checked={Boolean(highValueAckMap[msg.order_preview.confirmation_id])}
                          onChange={(e) =>
                            setHighValueAckMap((p) => ({
                              ...p,
                              [msg.order_preview!.confirmation_id]: e.target.checked,
                            }))
                          }
                        />
                        I explicitly approve placing this high-value order exceeding ₹2,000.
                      </label>
                    )}
                    <button
                      type="button"
                      disabled={sending}
                      onClick={() =>
                        sendChat("Confirm order", {
                          confirmation_id: msg.order_preview!.confirmation_id,
                          approved: true,
                          high_value_approved: Boolean(highValueAckMap[msg.order_preview!.confirmation_id]),
                        })
                      }
                      className="self-start inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold"
                    >
                      <Check className="w-3.5 h-3.5" /> Explicitly Confirm & Place Order
                    </button>
                  </div>
                )}

                {msg.placed_order && (
                  <div className="max-w-2xl w-full rounded-xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 p-3.5 text-xs flex items-center justify-between">
                    <div>
                      <div className="font-bold text-emerald-800 dark:text-emerald-200">
                        Order Placed ({msg.placed_order.status})
                      </div>
                      <div className="text-emerald-700 dark:text-emerald-300">
                        {msg.placed_order.restaurant_name} · ₹{msg.placed_order.total_amount}
                      </div>
                    </div>
                    <Link
                      href={`/orders/${msg.placed_order.id}`}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold"
                    >
                      Track Order
                    </Link>
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        {/* Message Input + Fast Bilingual Voice Capture */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendChat(input);
          }}
          className="flex gap-2"
        >
          <button
            type="button"
            disabled={!token || sending}
            onClick={startVoiceInput}
            aria-label={listening ? "Stop voice listening" : "Speak in Hindi or English"}
            className={`px-3.5 py-3 rounded-xl text-sm font-semibold flex items-center gap-1.5 transition shrink-0 ${
              listening
                ? "bg-rose-600 text-white animate-pulse"
                : "border border-stone-300 dark:border-stone-700 hover:border-brand-500 text-stone-700 dark:text-stone-200 disabled:opacity-50"
            }`}
          >
            {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4 text-brand-500" />}
            <span className="hidden sm:inline">{listening ? "Listening..." : langMode === "hi" ? "बोलें" : "Voice"}</span>
          </button>
          <input
            type="text"
            value={input}
            disabled={!token || sending}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              token
                ? langMode === "hi"
                  ? "बोलें या लिखें: 'मुझे 300 रुपये के अंदर कम तीखा पनीर चाहिए'..."
                  : "Speak or type (EN/हिन्दी): 'Find veg paneer under 300' or 'मुझे कम तीखा पनीर चाहिए'..."
                : "Sign in to chat with Genie..."
            }
            className="flex-1 rounded-xl card-surface px-4 py-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500"
          />
          <button
            type="submit"
            disabled={!token || sending || !input.trim()}
            className="px-5 py-3 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white text-sm font-semibold flex items-center gap-2 transition"
          >
            <Send className="w-4 h-4" />
            {sending ? "Thinking..." : "Send"}
          </button>
        </form>
      </div>
    </AppShell>
  );
}
