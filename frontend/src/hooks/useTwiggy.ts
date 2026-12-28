"use client";

import { useCallback, useEffect, useState } from "react";
import { API_URL, apiFetch, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useVoiceOutput } from "@/hooks/useVoiceOutput";

export type TwiggyVisualState =
  | "idle"
  | "listening"
  | "thinking"
  | "executing"
  | "approval"
  | "speaking"
  | "error";

export interface TwiggyRecommendation {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  veg_type: string;
  jain_friendly: boolean;
  price: number;
  eta_minutes: number;
  safety_status: string;
  cross_contamination_status?: string;
  reason?: string;
}

export interface TwiggyPendingProposal {
  proposal_id: string;
  action: string;
  status: string;
  arguments: Record<string, unknown>;
  preview_summary: Record<string, unknown>;
  idempotency_key: string;
  expires_at: string;
}

export interface TwiggyCheckoutPreview {
  confirmation_id: string;
  restaurant_id: string;
  restaurant_name: string;
  items: Array<{
    dish_id: string;
    dish_name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
  }>;
  subtotal: number;
  tax_amount: number;
  delivery_fee: number;
  discount_amount: number;
  total_amount: number;
  eta_minutes: number;
  safety_status: string;
  cross_contamination_status?: string;
  requires_high_value_ack: boolean;
  high_value_threshold?: number;
  expires_at?: string;
  disclaimer?: string;
}

export interface TwiggyMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
  language?: string;
  voice_summary?: string;
  provider?: string;
  latency_ms?: number;
  actions?: Array<{ tool: string; status: string }>;
  recommendations?: TwiggyRecommendation[];
  pending_actions?: TwiggyPendingProposal[];
  checkout_preview?: TwiggyCheckoutPreview | null;
}

export function useTwiggy() {
  const { token, refreshCart, notify } = useAuth();
  const voiceOut = useVoiceOutput();
  const stopVoiceOut = voiceOut.stop;
  const [conversationId, setConversationId] = useState<string | undefined>(undefined);
  const [messages, setMessages] = useState<TwiggyMessage[]>([]);
  const [language, setLanguage] = useState<"auto" | "en-IN" | "ta-IN" | "hi-IN">("auto");
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [busy, setBusy] = useState(false);
  const [statusState, setStatusState] = useState<TwiggyVisualState>("idle");
  const [statusLabel, setStatusLabel] = useState<string>("Ready");
  const [error, setError] = useState<string | null>(null);
  const [providerInfo, setProviderInfo] = useState<{
    ai_provider?: string;
    model?: string;
    model_available?: boolean;
    ollama_available?: boolean;
  }>({});

  useEffect(() => {
    stopVoiceOut();
    setConversationId(undefined);
    setMessages([]);
    setError(null);
    setStatusState("idle");
    setStatusLabel("Ready");
    apiFetch<{
      ai_provider?: string;
      model?: string;
      model_available?: boolean;
      ollama?: { available?: boolean };
    }>("/api/v1/agent/health")
      .then((h) =>
        setProviderInfo({
          ai_provider: h.ai_provider,
          model: h.model,
          model_available: h.model_available,
          ollama_available: h.ollama?.available,
        })
      )
      .catch(() => {});
  }, [token, stopVoiceOut]);

  useEffect(() => {
    if (voiceOut.speaking && !busy) {
      setStatusState("speaking");
    } else if (!voiceOut.speaking && statusState === "speaking") {
      setStatusState("idle");
    }
  }, [voiceOut.speaking, busy, statusState]);

  const sendMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      if (!token) {
        notify("Please sign in or generate an eval token first.", "error");
        return;
      }

      voiceOut.stop();
      setError(null);
      setBusy(true);
      setStatusState("thinking");
      setStatusLabel("Reasoning with Twiggy...");

      const userId = `u-${Date.now()}`;
      const assistantId = `a-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        { id: userId, role: "user", content: trimmed },
        { id: assistantId, role: "assistant", content: "", streaming: true },
      ]);

      type AgentRes = {
        conversation_id: string;
        reply: string;
        voice_summary: string;
        language: string;
        provider: string;
        actions: Array<{ tool: string; status: string }>;
        recommendations: TwiggyRecommendation[];
        pending_actions: TwiggyPendingProposal[];
        checkout_preview?: TwiggyCheckoutPreview | null;
        latency_ms: number;
      };

      const patchAssistant = (patch: Partial<TwiggyMessage>) => {
        setMessages((prev) => prev.map((m) => (m.id === assistantId ? { ...m, ...patch } : m)));
      };

      try {
        let finalData: AgentRes | null = null;
        let spokenEarly = false;
        const authToken = token || getStoredToken();
        const streamRes = await fetch(`${API_URL}/api/v1/agent/chat/stream`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
          },
          body: JSON.stringify({
            message: trimmed,
            conversation_id: conversationId,
            language,
          }),
        });

        if (streamRes.ok && streamRes.body && typeof streamRes.body.getReader === "function") {
          const reader = streamRes.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          let textAcc = "";
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const frames = buffer.split("\n\n");
            buffer = frames.pop() || "";
            for (const frame of frames) {
              const evM = frame.match(/^event:\s*(.+)$/m);
              const dtM = frame.match(/^data:\s*(.+)$/m);
              if (!evM || !dtM) continue;
              const evName = evM[1].trim();
              const parsed = JSON.parse(dtM[1]);
              if (evName === "status") {
                if (parsed.stage === "executing") {
                  setStatusState("executing");
                  setStatusLabel(`Running tool: ${parsed.tool || "catalog"}`);
                } else {
                  setStatusState("thinking");
                  setStatusLabel("Thinking...");
                }
              } else if (evName === "voice_chunk" && voiceEnabled && parsed.text && !spokenEarly) {
                spokenEarly = true;
                setStatusState("speaking");
                voiceOut.speak(parsed.text, parsed.language || "en-IN", assistantId);
              } else if (evName === "token" && parsed.delta) {
                textAcc += String(parsed.delta);
                patchAssistant({ content: textAcc });
              } else if (evName === "final") {
                finalData = parsed as AgentRes;
              }
            }
          }
        }

        if (!finalData) {
          finalData = await apiFetch<AgentRes>("/api/v1/agent/chat", {
            method: "POST",
            body: { message: trimmed, conversation_id: conversationId, language },
          });
        }

        setConversationId(finalData.conversation_id);
        patchAssistant({
          content: finalData.reply,
          streaming: false,
          language: finalData.language,
          voice_summary: finalData.voice_summary,
          provider: finalData.provider,
          latency_ms: finalData.latency_ms,
          actions: finalData.actions,
          recommendations: finalData.recommendations,
          pending_actions: finalData.pending_actions,
          checkout_preview: finalData.checkout_preview ?? null,
        });

        if (voiceEnabled && !spokenEarly && finalData.voice_summary) {
          voiceOut.speak(finalData.voice_summary, finalData.language || "en-IN", assistantId);
        }

        if (finalData.pending_actions && finalData.pending_actions.length > 0) {
          setStatusState("approval");
          setStatusLabel("Approval required");
        } else if (!voiceOut.speaking) {
          setStatusState("idle");
          setStatusLabel("Ready");
        }
        await refreshCart();
      } catch (e) {
        setMessages((prev) => prev.filter((m) => m.id !== assistantId));
        setStatusState("error");
        setStatusLabel("Request failed");
        setError(e instanceof Error ? e.message : "Twiggy request failed");
      } finally {
        setBusy(false);
      }
    },
    [token, conversationId, language, voiceEnabled, voiceOut, refreshCart, notify]
  );

  const decideProposal = useCallback(
    async (proposalId: string, decision: "confirm" | "cancel") => {
      try {
        setBusy(true);
        const res = await apiFetch<{
          proposal_id: string;
          action?: string;
          status: string;
          result?: Record<string, unknown>;
        }>(`/api/v1/agent/actions/${proposalId}/${decision}`, {
          method: "POST",
        });
        const isCheckout = res.action === "place_order";
        setMessages((prev) => {
          const updated = prev.map((m) => ({
            ...m,
            pending_actions: (m.pending_actions || []).map((p) =>
              p.proposal_id === proposalId ? { ...p, status: res.status } : p
            ),
          }));
          if (decision === "confirm" && isCheckout && res.status === "EXECUTED") {
            const orderId = String(res.result?.order_id || "");
            const total = res.result?.total_amount;
            updated.push({
              id: `order-${proposalId}-${Date.now()}`,
              role: "assistant",
              content:
                `Order placed successfully. Order ID: ${orderId}` +
                (total !== undefined ? ` · Total ₹${String(total)}` : "") +
                ". You can track its status from Orders.",
              language: "en-IN",
              pending_actions: [],
            });
          }
          return updated;
        });
        await refreshCart();
        setStatusState("idle");
        setStatusLabel("Ready");
        if (decision === "cancel") {
          notify(isCheckout ? "Checkout cancelled. No order was placed." : "Proposal cancelled cleanly.", "info");
        } else if (isCheckout) {
          const orderId = String(res.result?.order_id || "");
          notify(orderId ? `Order placed successfully (${orderId}).` : "Order placed successfully.", "success");
        } else {
          notify("Proposal confirmed and synced to your cart.", "success");
        }
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : "Action decision failed";
        const expired = /expired/i.test(errMsg);
        setMessages((prev) =>
          prev.map((m) => ({
            ...m,
            pending_actions: (m.pending_actions || []).map((p) =>
              p.proposal_id === proposalId ? { ...p, status: expired ? "EXPIRED" : "REJECTED" } : p
            ),
          }))
        );
        setStatusState("error");
        setStatusLabel(expired ? "Proposal expired" : "Proposal rejected");
        setError(errMsg);
        notify(errMsg, "error");
      } finally {
        setBusy(false);
      }
    },
    [refreshCart, notify]
  );

  const resetConversation = useCallback(() => {
    voiceOut.stop();
    setConversationId(undefined);
    setMessages([]);
    setError(null);
    setStatusState("idle");
    setStatusLabel("Ready");
  }, [voiceOut]);

  return {
    conversationId,
    messages,
    language,
    setLanguage,
    voiceEnabled,
    setVoiceEnabled,
    busy,
    statusState,
    setStatusState,
    statusLabel,
    error,
    providerInfo,
    voiceOut,
    sendMessage,
    decideProposal,
    resetConversation,
  };
}
