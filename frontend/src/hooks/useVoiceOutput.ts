"use client";

import { useCallback, useEffect, useState } from "react";

export function useVoiceOutput() {
  const [speaking, setSpeaking] = useState(false);
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [supported, setSupported] = useState(true);

  useEffect(() => {
    if (typeof window === "undefined") return;
    setSupported("speechSynthesis" in window);
    return () => {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const stop = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
    setSpeakingId(null);
  }, []);

  const speak = useCallback((text: string, language: string = "en-IN", msgId?: string) => {
    if (!text.trim()) return;
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = language === "auto" ? "en-IN" : language;
      utter.rate = 1.03;
      utter.pitch = 1.0;

      const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
      if (voices.length > 0) {
        const prefix = utter.lang.slice(0, 2).toLowerCase();
        const exact = voices.find((v) => v.lang.toLowerCase() === utter.lang.toLowerCase());
        const regional = voices.find((v) => v.lang.toLowerCase().startsWith(prefix));
        if (exact) utter.voice = exact;
        else if (regional) utter.voice = regional;
      }

      utter.onstart = () => {
        setSpeaking(true);
        setSpeakingId(msgId || "live");
      };
      utter.onend = () => {
        setSpeaking(false);
        setSpeakingId(null);
      };
      utter.onerror = () => {
        setSpeaking(false);
        setSpeakingId(null);
      };
      setSpeaking(true);
      setSpeakingId(msgId || "live");
      window.speechSynthesis.speak(utter);
    } catch {
      setSpeaking(false);
      setSpeakingId(null);
    }
  }, []);

  return { speaking, speakingId, supported, speak, stop };
}
