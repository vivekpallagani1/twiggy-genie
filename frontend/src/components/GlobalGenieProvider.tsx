"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/components/AuthProvider";
import { ApiClientError, api } from "@/lib/api";
import {
  detectLocalNavigationAction,
  validateUIAction,
  type ValidatedUIAction,
} from "@/lib/genieActions";
import type { ChatMessageOut, ParsedSSEEvent } from "@/lib/types";
import {
  getSpeechRecognitionConstructor,
  isSpeechSynthesisSupported,
  parseWakeTranscript,
  sanitizeTextForSpeech,
  shouldRestartRecognition,
  type SpeechRecognitionLike,
  type VoiceLanguage,
  type VoiceState,
} from "@/lib/voice";

export type GenieAnimationState =
  | "minimized"
  | "idle"
  | "wake"
  | "listening"
  | "understanding"
  | "executing"
  | "navigating"
  | "speaking"
  | "clarifying"
  | "confirming"
  | "success"
  | "error";

export interface GlobalToolTrace {
  id: string;
  tool: string;
  status: "running" | "done" | "error";
}

interface GlobalGenieContextValue {
  isOpen: boolean;
  setIsOpen: (open: boolean) => void;
  activeSessionId: string | null;
  messages: ChatMessageOut[];
  streaming: boolean;
  streamingText: string;
  toolTrace: GlobalToolTrace[];
  lastReply: string;
  error: string | null;
  voiceState: VoiceState;
  voiceSupported: boolean;
  voiceEnabled: boolean;
  permissionDenied: boolean;
  muted: boolean;
  setMuted: (m: boolean) => void;
  voiceLang: VoiceLanguage;
  setVoiceLang: (lang: VoiceLanguage) => void;
  transcriptDraft: string;
  setTranscriptDraft: (v: string) => void;
  mouthOpen: boolean;
  animState: GenieAnimationState;
  lastAction: ValidatedUIAction | null;
  sendCommand: (text: string, opts?: { speakReply?: boolean }) => Promise<void>;
  enableHeyGenie: () => Promise<void>;
  disableHeyGenie: () => void;
  stopSpeaking: () => void;
  replayLastReply: () => void;
  stopStreaming: () => void;
}

const GlobalGenieContext = createContext<GlobalGenieContextValue | undefined>(undefined);

export function GlobalGenieProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  const [isOpen, setIsOpen] = useState(false);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageOut[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [toolTrace, setToolTrace] = useState<GlobalToolTrace[]>([]);
  const [lastReply, setLastReply] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Voice & character state
  const [voiceState, setVoiceState] = useState<VoiceState>("disabled");
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [muted, setMuted] = useState(false);
  const [voiceLang, setVoiceLang] = useState<VoiceLanguage>("en-IN");
  const [transcriptDraft, setTranscriptDraft] = useState("");
  const [mouthOpen, setMouthOpen] = useState(false);
  const [animState, setAnimState] = useState<GenieAnimationState>("idle");
  const [lastAction, setLastAction] = useState<ValidatedUIAction | null>(null);

  const voiceSupported = typeof window !== "undefined" && Boolean(getSpeechRecognitionConstructor());

  const abortRef = useRef<AbortController | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const retryCountRef = useRef(0);
  const awaitCmdTimerRef = useRef<number | null>(null);
  const awaitingFollowupCmdRef = useRef(false);
  const isSpeakingRef = useRef(false);
  const voiceEnabledRef = useRef(false);
  const permissionDeniedRef = useRef(false);
  const mutedRef = useRef(false);
  const lastProcessedTranscriptRef = useRef<{ text: string; at: number }>({ text: "", at: 0 });
  const mouthTimerRef = useRef<number | null>(null);

  voiceEnabledRef.current = voiceEnabled;
  permissionDeniedRef.current = permissionDenied;
  mutedRef.current = muted;

  // Reset session when user changes
  useEffect(() => {
    setActiveSessionId(null);
    setMessages([]);
    setToolTrace([]);
    setStreamingText("");
  }, [user?.id]);

  const stopSpeaking = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    if (mouthTimerRef.current !== null) {
      window.clearInterval(mouthTimerRef.current);
      mouthTimerRef.current = null;
    }
    isSpeakingRef.current = false;
    setMouthOpen(false);
    setVoiceState(voiceEnabledRef.current ? "standby" : "disabled");
    setAnimState("idle");
  }, []);

  const speakText = useCallback(
    (rawText: string) => {
      if (mutedRef.current || !isSpeechSynthesisSupported()) return;
      const clean = sanitizeTextForSpeech(rawText);
      if (!clean) return;

      // Pause recognition so Genie does not hear itself
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }

      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(clean);
      utter.lang = voiceLang;
      utter.rate = 1.02;

      const startMouthFallback = () => {
        if (mouthTimerRef.current !== null) window.clearInterval(mouthTimerRef.current);
        mouthTimerRef.current = window.setInterval(() => {
          setMouthOpen((prev) => !prev);
        }, 160);
      };

      utter.onstart = () => {
        isSpeakingRef.current = true;
        setVoiceState("speaking");
        setAnimState("speaking");
        startMouthFallback();
      };
      utter.onboundary = () => {
        setMouthOpen((prev) => !prev);
      };
      const finish = () => {
        if (mouthTimerRef.current !== null) {
          window.clearInterval(mouthTimerRef.current);
          mouthTimerRef.current = null;
        }
        isSpeakingRef.current = false;
        setMouthOpen(false);
        setVoiceState(voiceEnabledRef.current ? "standby" : "completed");
        setAnimState("idle");
        if (voiceEnabledRef.current && recognitionRef.current && !permissionDeniedRef.current) {
          try {
            recognitionRef.current.start();
          } catch {
            // ignore already-started errors
          }
        }
      };
      utter.onend = finish;
      utter.onerror = finish;
      window.speechSynthesis.speak(utter);
    },
    [voiceLang],
  );

  const replayLastReply = useCallback(() => {
    if (lastReply) {
      speakText(lastReply);
    }
  }, [lastReply, speakText]);

  const executeValidatedAction = useCallback(
    (action: ValidatedUIAction) => {
      setLastAction(action);
      setAnimState("navigating");
      if (action.route !== pathname) {
        router.push(action.route);
      }
      window.setTimeout(() => {
        setAnimState((cur) => (cur === "navigating" ? "success" : cur));
      }, 900);
    },
    [pathname, router],
  );

  const ensureSessionId = useCallback(async (): Promise<string> => {
    if (activeSessionId) return activeSessionId;
    const list = await api.listGenieSessions();
    if (list.length > 0) {
      setActiveSessionId(list[0].id);
      const detail = await api.getGenieSession(list[0].id);
      setMessages(detail.messages);
      return list[0].id;
    }
    const created = await api.createGenieSession("Genie Assistant");
    setActiveSessionId(created.id);
    return created.id;
  }, [activeSessionId]);

  const sendCommand = useCallback(
    async (rawText: string, opts?: { speakReply?: boolean }) => {
      const text = rawText.trim();
      if (!text || streaming) return;

      setError(null);
      setTranscriptDraft("");
      setIsOpen(true);

      // Handle unauthenticated visitors cleanly without collecting passwords
      if (!user) {
        const localNav = detectLocalNavigationAction(text);
        const userMsg: ChatMessageOut = {
          id: `local-u-${Date.now()}`,
          role: "user",
          content: text,
          tool_calls: null,
          tool_results: null,
          metadata: null,
          created_at: new Date().toISOString(),
        };
        const reply =
          localNav && (localNav.target === "restaurants" || localNav.target === "home" || localNav.target === "login" || localNav.target === "register")
            ? `Opening ${localNav.target}. Please log in or register to order with Genie.`
            : "Please log in or create an account so I can check your dietary preferences, cart, and orders.";
        const botMsg: ChatMessageOut = {
          id: `local-a-${Date.now()}`,
          role: "assistant",
          content: reply,
          tool_calls: null,
          tool_results: null,
          metadata: null,
          created_at: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, userMsg, botMsg]);
        setLastReply(reply);
        if (localNav && (localNav.target === "restaurants" || localNav.target === "home" || localNav.target === "login" || localNav.target === "register")) {
          executeValidatedAction(localNav);
        } else {
          setAnimState("clarifying");
        }
        if (opts?.speakReply) speakText(reply);
        return;
      }

      const tempUserMsg: ChatMessageOut = {
        id: `temp-${Date.now()}`,
        role: "user",
        content: text,
        tool_calls: null,
        tool_results: null,
        metadata: null,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, tempUserMsg]);
      setStreaming(true);
      setStreamingText("");
      setToolTrace([]);
      setVoiceState("understanding");
      setAnimState("understanding");

      const controller = new AbortController();
      abortRef.current = controller;

      let replyAccum = "";
      let pendingNav: ValidatedUIAction | null = null;

      try {
        const sid = await ensureSessionId();
        await api.streamGenieMessage(
          sid,
          text,
          (ev: ParsedSSEEvent) => {
            if (ev.event === "tool_start") {
              setVoiceState("executing");
              setAnimState("executing");
              const id = String(ev.data.tool_call_id || `${ev.data.tool}-${Date.now()}`);
              const tool = String(ev.data.tool || "tool");
              setToolTrace((prev) => [...prev, { id, tool, status: "running" }]);
            } else if (ev.event === "tool_end") {
              const id = String(ev.data.tool_call_id || "");
              setToolTrace((prev) => prev.map((t) => (t.id === id ? { ...t, status: "done" } : t)));
            } else if (ev.event === "tool_error") {
              const id = String(ev.data.tool_call_id || "");
              setToolTrace((prev) => prev.map((t) => (t.id === id ? { ...t, status: "error" } : t)));
            } else if (ev.event === "ui_action") {
              const validated = validateUIAction(ev.data);
              if (validated) {
                pendingNav = validated;
                executeValidatedAction(validated);
              }
            } else if (ev.event === "confirmation_required") {
              setVoiceState("waiting_confirmation");
              setAnimState("confirming");
            } else if (ev.event === "text_delta") {
              const d = String(ev.data.delta || "");
              replyAccum += d;
              setStreamingText(replyAccum);
            } else if (ev.event === "message_complete") {
              const finalReply = String(ev.data.reply || replyAccum);
              replyAccum = finalReply;
              setLastReply(finalReply);
              const botMsg: ChatMessageOut = {
                id: String(ev.data.message_id || `bot-${Date.now()}`),
                role: "assistant",
                content: finalReply,
                tool_calls: null,
                tool_results: null,
                metadata: (ev.data.metadata as Record<string, unknown>) || null,
                created_at: new Date().toISOString(),
              };
              setMessages((prev) => [...prev, botMsg]);
              setStreamingText("");
              if (!pendingNav) {
                const localNav = detectLocalNavigationAction(text);
                if (localNav) executeValidatedAction(localNav);
              }
              if (opts?.speakReply) {
                speakText(finalReply);
              } else {
                setAnimState((cur) => (cur === "confirming" ? "confirming" : "success"));
                setVoiceState(voiceEnabledRef.current ? "standby" : "completed");
              }
            } else if (ev.event === "error") {
              setError(String(ev.data.message || "Genie encountered an error."));
              setAnimState("error");
              setVoiceState("error");
            }
          },
          controller.signal,
        );
      } catch (err) {
        if ((err as Error)?.name !== "AbortError") {
          const msg = err instanceof ApiClientError ? err.message : "Failed to reach Genie.";
          setError(msg);
          setAnimState("error");
          setVoiceState("error");
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [ensureSessionId, executeValidatedAction, speakText, streaming, user],
  );

  const disableHeyGenie = useCallback(() => {
    setVoiceEnabled(false);
    voiceEnabledRef.current = false;
    awaitingFollowupCmdRef.current = false;
    if (awaitCmdTimerRef.current !== null) {
      window.clearTimeout(awaitCmdTimerRef.current);
      awaitCmdTimerRef.current = null;
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      // ignore
    }
    recognitionRef.current = null;
    setVoiceState("disabled");
    setAnimState("idle");
  }, []);

  const enableHeyGenie = useCallback(async () => {
    const Ctor = getSpeechRecognitionConstructor();
    if (!Ctor) {
      setError("Hands-free voice recognition is not supported in this browser. Text commands still work!");
      setVoiceState("error");
      return;
    }
    setError(null);
    setPermissionDenied(false);
    setVoiceState("requesting_permission");

    // Request mic permission explicitly if navigator.mediaDevices is available
    if (typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((t) => t.stop());
      } catch {
        setPermissionDenied(true);
        setVoiceEnabled(false);
        setVoiceState("error");
        setError("Microphone permission was denied. You can still type commands to Genie anytime.");
        return;
      }
    }

    const rec = new Ctor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = voiceLang;
    retryCountRef.current = 0;

    rec.onresult = (ev) => {
      let interim = "";
      let finalChunk = "";
      for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
        const item = ev.results[i];
        const t = item[0]?.transcript || "";
        if (item.isFinal) {
          finalChunk += ` ${t}`;
        } else {
          interim += ` ${t}`;
        }
      }
      if (interim.trim()) {
        setTranscriptDraft(interim.trim());
        if (awaitingFollowupCmdRef.current) {
          setVoiceState("listening");
          setAnimState("listening");
        }
      }
      const finalized = finalChunk.trim();
      if (!finalized) return;

      // Deduplicate identical consecutive browser speech events within 1.5s
      const now = Date.now();
      if (
        lastProcessedTranscriptRef.current.text === finalized.toLowerCase() &&
        now - lastProcessedTranscriptRef.current.at < 1500
      ) {
        return;
      }
      lastProcessedTranscriptRef.current = { text: finalized.toLowerCase(), at: now };

      const parsed = parseWakeTranscript(finalized);
      if (parsed.hasWakeWord) {
        setIsOpen(true);
        if (parsed.isStopListening) {
          disableHeyGenie();
          return;
        }
        if (parsed.command) {
          awaitingFollowupCmdRef.current = false;
          setVoiceState("wake_detected");
          setAnimState("wake");
          setTranscriptDraft(parsed.command);
          void sendCommand(parsed.command, { speakReply: true });
        } else {
          awaitingFollowupCmdRef.current = true;
          setVoiceState("listening");
          setAnimState("listening");
          speakText("Yes, I'm listening.");
          if (awaitCmdTimerRef.current !== null) window.clearTimeout(awaitCmdTimerRef.current);
          awaitCmdTimerRef.current = window.setTimeout(() => {
            awaitingFollowupCmdRef.current = false;
            if (voiceEnabledRef.current) {
              setVoiceState("standby");
              setAnimState("idle");
            }
          }, 8000);
        }
      } else if (awaitingFollowupCmdRef.current) {
        awaitingFollowupCmdRef.current = false;
        if (awaitCmdTimerRef.current !== null) {
          window.clearTimeout(awaitCmdTimerRef.current);
          awaitCmdTimerRef.current = null;
        }
        setTranscriptDraft(finalized);
        void sendCommand(finalized, { speakReply: true });
      }
      // Non-command standby transcripts are discarded locally and never sent to the backend.
    };

    rec.onerror = (ev) => {
      if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
        setPermissionDenied(true);
        setVoiceEnabled(false);
        setVoiceState("error");
        setError("Microphone permission denied. Text commands remain active.");
        return;
      }
      retryCountRef.current += 1;
    };

    rec.onend = () => {
      const canRestart = shouldRestartRecognition({
        enabled: voiceEnabledRef.current,
        isPageVisible: typeof document !== "undefined" ? document.visibilityState === "visible" : true,
        isSupported: Boolean(getSpeechRecognitionConstructor()),
        isSpeaking: isSpeakingRef.current,
        permissionDenied: permissionDeniedRef.current,
        retryCount: retryCountRef.current,
      });
      if (canRestart) {
        window.setTimeout(() => {
          try {
            rec.start();
          } catch {
            // ignore
          }
        }, 400 * Math.min(4, retryCountRef.current + 1));
      }
    };

    recognitionRef.current = rec;
    setVoiceEnabled(true);
    voiceEnabledRef.current = true;
    setVoiceState("standby");
    try {
      rec.start();
    } catch {
      // ignore
    }
  }, [disableHeyGenie, sendCommand, speakText, voiceLang]);

  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      stopSpeaking();
    };
  }, [stopSpeaking]);

  return (
    <GlobalGenieContext.Provider
      value={{
        isOpen,
        setIsOpen,
        activeSessionId,
        messages,
        streaming,
        streamingText,
        toolTrace,
        lastReply,
        error,
        voiceState,
        voiceSupported,
        voiceEnabled,
        permissionDenied,
        muted,
        setMuted,
        voiceLang,
        setVoiceLang,
        transcriptDraft,
        setTranscriptDraft,
        mouthOpen,
        animState,
        lastAction,
        sendCommand,
        enableHeyGenie,
        disableHeyGenie,
        stopSpeaking,
        replayLastReply,
        stopStreaming,
      }}
    >
      {children}
    </GlobalGenieContext.Provider>
  );
}

export function useGlobalGenie(): GlobalGenieContextValue {
  const ctx = useContext(GlobalGenieContext);
  if (!ctx) {
    throw new Error("useGlobalGenie must be used inside GlobalGenieProvider.");
  }
  return ctx;
}
