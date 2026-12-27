"use client";

import { useCallback, useEffect, useRef, useState } from "react";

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
  onstart: (() => void) | null;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev?: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

export function useVoiceInput(onFinalTranscript: (transcript: string) => void) {
  const [listening, setListening] = useState(false);
  const [transcriptPreview, setTranscriptPreview] = useState("");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [supported, setSupported] = useState(true);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const win = window as unknown as {
      SpeechRecognition?: SpeechRecognitionCtor;
      webkitSpeechRecognition?: SpeechRecognitionCtor;
    };
    setSupported(Boolean(win.SpeechRecognition || win.webkitSpeechRecognition));
    return () => {
      recognitionRef.current?.stop();
    };
  }, []);

  const stop = useCallback(() => {
    recognitionRef.current?.stop();
    setListening(false);
  }, []);

  const start = useCallback(
    (language: string = "en-IN") => {
      if (typeof window === "undefined") return;
      const win = window as unknown as {
        SpeechRecognition?: SpeechRecognitionCtor;
        webkitSpeechRecognition?: SpeechRecognitionCtor;
      };
      const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
      if (!Ctor) {
        setSupported(false);
        setVoiceError("Voice recognition requires Chrome, Edge, or Safari. Please type your message below.");
        return;
      }

      setVoiceError(null);
      const rec = new Ctor();
      rec.lang = language === "auto" ? "en-IN" : language;
      rec.continuous = false;
      rec.interimResults = true;
      rec.maxAlternatives = 1;

      let latest = "";
      let submitted = false;
      rec.onstart = () => setListening(true);
      rec.onresult = (ev) => {
        const idx = ev.results.length - 1;
        const row = ev.results[idx];
        if (!row || !row[0]) return;
        latest = row[0].transcript.trim();
        setTranscriptPreview(latest);
        if (row.isFinal && latest && !submitted) {
          submitted = true;
          setListening(false);
          rec.stop();
          onFinalTranscript(latest);
        }
      };
      rec.onerror = (ev) => {
        setListening(false);
        setVoiceError(
          ev?.error === "not-allowed"
            ? "Microphone permission denied. Please enable mic access or type your message."
            : "Voice capture stopped."
        );
      };
      rec.onend = () => {
        setListening(false);
        if (latest && !submitted) {
          submitted = true;
          onFinalTranscript(latest);
        }
      };

      recognitionRef.current = rec;
      rec.start();
    },
    [onFinalTranscript]
  );

  return { listening, transcriptPreview, voiceError, supported, start, stop, clearPreview: () => setTranscriptPreview("") };
}
