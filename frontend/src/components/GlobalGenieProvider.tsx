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
import { AdaptiveVadTracker, encodeWav16kMono } from "@/lib/vadRecorder";
import {
  clearVoiceEnabledPreference,
  computeBackoffMs,
  getSpeechRecognitionConstructor,
  isSpeechSynthesisSupported,
  loadVoicePreferences,
  parseIdleCommand,
  parseInterruptionCommand,
  parseWakeTranscript,
  sanitizeTextForSpeech,
  saveVoicePreferences,
  selectPreferredVoice,
  shouldRestartRecognition,
  type SpeechRecognitionLike,
  type VoiceDiagnostics,
  type VoiceLanguage,
  type VoiceState,
} from "@/lib/voice";

export type GenieAnimationState =
  | "disabled"
  | "minimized"
  | "idle"
  | "standby"
  | "wake"
  | "listening"
  | "understanding"
  | "executing"
  | "navigating"
  | "speaking"
  | "followup_listening"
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
  diagnostics: VoiceDiagnostics;
  recordingClip: boolean;
  speechBubble: string | null;
  clearSpeechBubble: () => void;
  sendCommand: (text: string, opts?: { speakReply?: boolean; fromVoice?: boolean }) => Promise<void>;
  enableHeyGenie: () => Promise<void>;
  tapToSpeak: () => Promise<void>;
  stopRecordingClip: () => void;
  disableHeyGenie: () => void;
  stopSpeaking: () => void;
  replayLastReply: () => void;
  stopStreaming: () => void;
}

const GlobalGenieContext = createContext<GlobalGenieContextValue | undefined>(undefined);

const INITIAL_DIAGNOSTICS: VoiceDiagnostics = {
  browserSupported: false,
  permissionState: "unknown",
  microphoneConnected: false,
  audioTrackState: "none",
  audioSignalDetected: false,
  audioLevel: 0,
  recognitionEngine: "none",
  recognitionRunning: false,
  lastRecognitionEvent: "none",
  lastInterimTranscript: "",
  lastFinalTranscript: "",
  wakeWordDetected: false,
  commandSubmitted: "",
  lastError: null,
  speechPlaybackActive: false,
  restartAttempts: 0,
  followupWindowActive: false,
  events: [],
};

export function GlobalGenieProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const userRef = useRef(user);
  userRef.current = user;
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

  const [voiceSupported, setVoiceSupported] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>("disabled");
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [muted, setMutedState] = useState(false);
  const [voiceLang, setVoiceLangState] = useState<VoiceLanguage>("en-IN");
  const [transcriptDraft, setTranscriptDraft] = useState("");
  const [mouthOpen, setMouthOpen] = useState(false);
  const [animState, setAnimState] = useState<GenieAnimationState>("disabled");
  const [lastAction, setLastAction] = useState<ValidatedUIAction | null>(null);
  const [diagnostics, setDiagnostics] = useState<VoiceDiagnostics>(INITIAL_DIAGNOSTICS);
  const [recordingClip, setRecordingClip] = useState(false);
  const [speechBubble, setSpeechBubble] = useState<string | null>(null);

  const bubbleTimerRef = useRef<number | null>(null);
  const speechGenerationRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const recognitionRunningRef = useRef(false);
  const fatalErrorRef = useRef(false);
  const retryCountRef = useRef(0);
  const awaitCmdTimerRef = useRef<number | null>(null);
  const followupTimerRef = useRef<number | null>(null);
  const restartTimerRef = useRef<number | null>(null);
  const awaitingFollowupCmdRef = useRef(false);
  const followupWindowActiveRef = useRef(false);
  const isSpeakingRef = useRef(false);
  const voiceEnabledRef = useRef(false);
  const permissionDeniedRef = useRef(false);
  const mutedRef = useRef(false);
  const voiceLangRef = useRef<VoiceLanguage>("en-IN");
  const lastProcessedTranscriptRef = useRef<{ text: string; at: number }>({ text: "", at: 0 });
  const speechEndedAtRef = useRef<number>(0);
  const lastSpokenReplyRef = useRef<string>("");
  const mouthTimerRef = useRef<number | null>(null);
  const speechFallbackTimerRef = useRef<number | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const meterTimerRef = useRef<number | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const vadProcessorRef = useRef<ScriptProcessorNode | null>(null);
  const vadTrackerRef = useRef<AdaptiveVadTracker | null>(null);
  const continuousVadActiveRef = useRef(false);
  const submittingVoiceRef = useRef(false);
  const sendCommandRef = useRef<
    (text: string, opts?: { speakReply?: boolean; fromVoice?: boolean }) => Promise<void>
  >(async () => {});

  voiceEnabledRef.current = voiceEnabled;
  permissionDeniedRef.current = permissionDenied;
  mutedRef.current = muted;
  voiceLangRef.current = voiceLang;

  const pushDiagEvent = useCallback((label: string, patch?: Partial<VoiceDiagnostics>) => {
    setDiagnostics((prev) => ({
      ...prev,
      ...patch,
      lastRecognitionEvent: label,
      events: [...prev.events.slice(-11), `${new Date().toLocaleTimeString()} ${label}`],
    }));
  }, []);

  const clearSpeechBubble = useCallback(() => {
    if (bubbleTimerRef.current !== null) {
      window.clearTimeout(bubbleTimerRef.current);
      bubbleTimerRef.current = null;
    }
    setSpeechBubble(null);
  }, []);

  const showSpeechBubble = useCallback((text: string, ttlMs = 5500) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    const concise = trimmed.length > 140 ? `${trimmed.slice(0, 137)}...` : trimmed;
    setSpeechBubble(concise);
    if (bubbleTimerRef.current !== null) {
      window.clearTimeout(bubbleTimerRef.current);
    }
    bubbleTimerRef.current = window.setTimeout(() => {
      setSpeechBubble(null);
      bubbleTimerRef.current = null;
    }, ttlMs);
  }, []);

  const setMuted = useCallback((m: boolean) => {
    setMutedState(m);
    mutedRef.current = m;
    saveVoicePreferences({
      enabled: voiceEnabledRef.current,
      lang: voiceLangRef.current,
      muted: m,
    });
  }, []);

  const setVoiceLang = useCallback((lang: VoiceLanguage) => {
    setVoiceLangState(lang);
    voiceLangRef.current = lang;
    saveVoicePreferences({
      enabled: voiceEnabledRef.current,
      lang,
      muted: mutedRef.current,
    });
    if (recognitionRef.current) {
      recognitionRef.current.lang = lang;
    }
  }, []);

  // Stop Web Audio API signal meter, VAD processor & release microphone stream
  const stopAudioMeter = useCallback(() => {
    if (meterTimerRef.current !== null) {
      window.clearInterval(meterTimerRef.current);
      meterTimerRef.current = null;
    }
    if (vadProcessorRef.current) {
      try {
        vadProcessorRef.current.disconnect();
      } catch {
        // ignore
      }
      vadProcessorRef.current = null;
    }
    vadTrackerRef.current = null;
    continuousVadActiveRef.current = false;
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    setDiagnostics((prev) => ({
      ...prev,
      microphoneConnected: false,
      audioTrackState: "stopped",
      audioSignalDetected: false,
      audioLevel: 0,
    }));
  }, []);

  // Attach real Web Audio API AnalyserNode meter + optional local VAD processor to active microphone MediaStream
  const startAudioMeter = useCallback(
    (stream: MediaStream) => {
      stopAudioMeter();
      mediaStreamRef.current = stream;
      const track = stream.getAudioTracks()[0];
      const trackState = track
        ? `enabled=${track.enabled},muted=${track.muted},ready=${track.readyState}`
        : "none";

      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;

      if (!AudioCtx || !track) {
        setDiagnostics((prev) => ({
          ...prev,
          microphoneConnected: Boolean(track),
          audioTrackState: trackState,
        }));
        return;
      }

      try {
        const ctx = new AudioCtx();
        audioCtxRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);
        const data = new Uint8Array(analyser.frequencyBinCount);

        // Lightweight ScriptProcessor -> zero-gain sink feeds AdaptiveVadTracker when continuous VAD is active
        if (typeof ctx.createScriptProcessor === "function") {
          const processor = ctx.createScriptProcessor(4096, 1, 1);
          const silentGain = ctx.createGain();
          silentGain.gain.value = 0;
          processor.onaudioprocess = (ev) => {
            if (continuousVadActiveRef.current && vadTrackerRef.current) {
              vadTrackerRef.current.pushFrame(ev.inputBuffer.getChannelData(0));
            }
          };
          source.connect(processor);
          processor.connect(silentGain);
          silentGain.connect(ctx.destination);
          vadProcessorRef.current = processor;
        }

        meterTimerRef.current = window.setInterval(() => {
          analyser.getByteTimeDomainData(data);
          let sumSq = 0;
          for (let i = 0; i < data.length; i += 1) {
            const centered = (data[i] - 128) / 128;
            sumSq += centered * centered;
          }
          const rms = Math.sqrt(sumSq / data.length);
          const level = Math.min(100, Math.round(rms * 320));
          const curTrack = stream.getAudioTracks()[0];
          const curState = curTrack
            ? `enabled=${curTrack.enabled},muted=${curTrack.muted},ready=${curTrack.readyState}`
            : "none";
          setDiagnostics((prev) => ({
            ...prev,
            microphoneConnected: Boolean(curTrack && curTrack.readyState === "live"),
            audioTrackState: curState,
            audioLevel: level,
            audioSignalDetected: prev.audioSignalDetected || level >= 4,
          }));
        }, 120);
      } catch {
        setDiagnostics((prev) => ({
          ...prev,
          microphoneConnected: Boolean(track),
          audioTrackState: trackState,
        }));
      }
    },
    [stopAudioMeter],
  );

  const openFollowupWindow = useCallback(() => {
    if (!voiceEnabledRef.current) return;
    followupWindowActiveRef.current = true;
    const isVad = continuousVadActiveRef.current;
    setVoiceState(isVad ? "continuous_listening" : "followup_listening");
    setAnimState(isVad ? "listening" : "followup_listening");
    setDiagnostics((prev) => ({ ...prev, followupWindowActive: true }));
    if (isVad) {
      vadTrackerRef.current?.resume();
    }
    if (followupTimerRef.current !== null) {
      window.clearTimeout(followupTimerRef.current);
    }
    followupTimerRef.current = window.setTimeout(() => {
      followupWindowActiveRef.current = false;
      setDiagnostics((prev) => ({ ...prev, followupWindowActive: false }));
      if (!voiceEnabledRef.current || isSpeakingRef.current) return;
      if (continuousVadActiveRef.current) {
        // Honest inactivity timeout for continuous VAD (no fake wake-word standby)
        continuousVadActiveRef.current = false;
        setVoiceEnabled(false);
        voiceEnabledRef.current = false;
        stopAudioMeter();
        setVoiceState("inactivity_paused");
        setAnimState("idle");
        pushDiagEvent("vad:inactivity-paused", { recognitionRunning: false });
      } else {
        setVoiceState("standby");
        setAnimState("standby");
      }
    }, 30_000);
  }, [pushDiagEvent, stopAudioMeter]);

  const safeRestartRecognition = useCallback((delayMs = 250) => {
    const rec = recognitionRef.current;
    if (!rec) return;
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
    }
    const canRestart = shouldRestartRecognition({
      enabled: voiceEnabledRef.current,
      isPageVisible: typeof document !== "undefined" ? document.visibilityState === "visible" : true,
      isSupported: Boolean(getSpeechRecognitionConstructor()),
      isSpeaking: isSpeakingRef.current,
      permissionDenied: permissionDeniedRef.current,
      fatalError: fatalErrorRef.current,
      alreadyRunning: recognitionRunningRef.current,
      retryCount: retryCountRef.current,
    });
    if (!canRestart) return;

    restartTimerRef.current = window.setTimeout(() => {
      if (
        isSpeakingRef.current ||
        !voiceEnabledRef.current ||
        recognitionRunningRef.current ||
        fatalErrorRef.current
      ) {
        return;
      }
      try {
        rec.start();
      } catch {
        // Already running; safe to ignore
      }
    }, delayMs);
  }, []);

  const cancelSpeechPlayback = useCallback(() => {
    speechGenerationRef.current += 1;
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    if (mouthTimerRef.current !== null) {
      window.clearInterval(mouthTimerRef.current);
      mouthTimerRef.current = null;
    }
    if (speechFallbackTimerRef.current !== null) {
      window.clearTimeout(speechFallbackTimerRef.current);
      speechFallbackTimerRef.current = null;
    }
    isSpeakingRef.current = false;
    setMouthOpen(false);
    vadTrackerRef.current?.setBargeInMode(false);
    setDiagnostics((prev) => ({ ...prev, speechPlaybackActive: false }));
  }, []);

  const stopSpeaking = useCallback(() => {
    cancelSpeechPlayback();
    setVoiceState(
      voiceEnabledRef.current
        ? continuousVadActiveRef.current
          ? "continuous_listening"
          : followupWindowActiveRef.current
            ? "followup_listening"
            : "standby"
        : "disabled",
    );
    setAnimState(
      voiceEnabledRef.current
        ? continuousVadActiveRef.current
          ? "listening"
          : followupWindowActiveRef.current
            ? "followup_listening"
            : "standby"
        : "disabled",
    );
    if (continuousVadActiveRef.current) {
      vadTrackerRef.current?.resume();
    }
    safeRestartRecognition();
  }, [cancelSpeechPlayback, safeRestartRecognition]);

  const speakText = useCallback(
    (rawText: string, opts?: { openFollowupAfter?: boolean }) => {
      if (mutedRef.current || !isSpeechSynthesisSupported()) {
        if (opts?.openFollowupAfter) openFollowupWindow();
        return;
      }
      const clean = sanitizeTextForSpeech(rawText);
      if (!clean) {
        if (opts?.openFollowupAfter) openFollowupWindow();
        return;
      }

      cancelSpeechPlayback();
      const gen = speechGenerationRef.current;
      isSpeakingRef.current = true;
      lastSpokenReplyRef.current = clean;

      // Enable barge-in VAD while Genie speaks (never pauses VAD completely when continuous mode is active)
      if (continuousVadActiveRef.current && vadTrackerRef.current) {
        vadTrackerRef.current.setBargeInMode(true);
        vadTrackerRef.current.resume();
      }

      const utter = new SpeechSynthesisUtterance(clean);
      utter.lang = voiceLangRef.current;
      utter.rate = 1.02;
      const preferredVoice = selectPreferredVoice(voiceLangRef.current);
      if (preferredVoice) {
        utter.voice = preferredVoice;
      }

      let finished = false;
      const startMouthFallback = () => {
        if (mouthTimerRef.current !== null) window.clearInterval(mouthTimerRef.current);
        mouthTimerRef.current = window.setInterval(() => {
          setMouthOpen((prev) => !prev);
        }, 150);
      };

      const finish = (reason: string) => {
        if (finished || speechGenerationRef.current !== gen) return;
        finished = true;
        if (mouthTimerRef.current !== null) {
          window.clearInterval(mouthTimerRef.current);
          mouthTimerRef.current = null;
        }
        if (speechFallbackTimerRef.current !== null) {
          window.clearTimeout(speechFallbackTimerRef.current);
          speechFallbackTimerRef.current = null;
        }
        isSpeakingRef.current = false;
        speechEndedAtRef.current = Date.now();
        setMouthOpen(false);
        vadTrackerRef.current?.setBargeInMode(false);
        pushDiagEvent(`speech:${reason}`, { speechPlaybackActive: false });
        if (opts?.openFollowupAfter) {
          openFollowupWindow();
        } else {
          const isVad = continuousVadActiveRef.current;
          setVoiceState(voiceEnabledRef.current ? (isVad ? "continuous_listening" : "standby") : "disabled");
          setAnimState(voiceEnabledRef.current ? (isVad ? "listening" : "standby") : "idle");
          if (isVad) vadTrackerRef.current?.resume();
        }
        safeRestartRecognition();
      };

      utter.onstart = () => {
        if (speechGenerationRef.current !== gen) return;
        setVoiceState("speaking");
        setAnimState("speaking");
        pushDiagEvent("speech:start", { speechPlaybackActive: true });
        startMouthFallback();
      };
      utter.onboundary = () => {
        if (speechGenerationRef.current !== gen) return;
        setMouthOpen((prev) => !prev);
      };
      utter.onend = () => finish("end");
      utter.onerror = () => finish("error");

      const estDurationMs = Math.max(4000, Math.min(25_000, clean.length * 85));
      speechFallbackTimerRef.current = window.setTimeout(() => finish("timeout"), estDurationMs);

      window.speechSynthesis.speak(utter);
    },
    [cancelSpeechPlayback, openFollowupWindow, pushDiagEvent, safeRestartRecognition],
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
      if (action.type === "scroll") {
        if (typeof window !== "undefined") {
          if (action.target === "scroll_down") window.scrollBy({ top: 480, behavior: "smooth" });
          else if (action.target === "scroll_up") window.scrollBy({ top: -480, behavior: "smooth" });
          else if (action.target === "scroll_top") window.scrollTo({ top: 0, behavior: "smooth" });
          else if (action.target === "scroll_bottom") {
            window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
          }
        }
      } else {
        const currentFull =
          typeof window !== "undefined" ? `${pathname}${window.location.search}` : pathname;
        if (action.target === "back") {
          router.back();
        } else if (action.target === "forward") {
          router.forward();
        } else if (action.route !== currentFull) {
          router.push(action.route);
        }
      }
      window.setTimeout(() => {
        setAnimState((cur) =>
          cur === "navigating"
            ? voiceEnabledRef.current
              ? followupWindowActiveRef.current
                ? "followup_listening"
                : "standby"
              : "success"
            : cur,
        );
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
    async (rawText: string, opts?: { speakReply?: boolean; fromVoice?: boolean }) => {
      const text = rawText.trim();
      if (!text || streaming) return;

      setError(null);
      setTranscriptDraft("");
      setIsOpen(true);
      pushDiagEvent("cmd:submit", { commandSubmitted: text });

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
          localNav &&
          (localNav.target === "restaurants" ||
            localNav.target === "home" ||
            localNav.target === "login" ||
            localNav.target === "register")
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
        if (
          localNav &&
          (localNav.target === "restaurants" ||
            localNav.target === "home" ||
            localNav.target === "login" ||
            localNav.target === "register")
        ) {
          executeValidatedAction(localNav);
        } else {
          setAnimState("clarifying");
        }
        if (opts?.speakReply) {
          speakText(reply, { openFollowupAfter: opts.fromVoice });
        }
        return;
      }

      const currentPath =
        typeof window !== "undefined" ? window.location.pathname : pathname || "/";
      const localNavImmediate = detectLocalNavigationAction(text, currentPath);
      if (localNavImmediate) {
        let resolvedAction = localNavImmediate;
        if (localNavImmediate.target === "order_tracking") {
          try {
            const orders = await api.listOrders();
            if (orders.length > 0) {
              resolvedAction = {
                ...localNavImmediate,
                route: `/orders/${orders[0].id}`,
              };
            }
          } catch {
            // fall back to /orders
          }
        }
        const alreadyThere =
          resolvedAction.type === "navigate" &&
          resolvedAction.target !== "back" &&
          resolvedAction.target !== "forward" &&
          resolvedAction.route === currentPath;
        const navReply =
          resolvedAction.type === "scroll"
            ? "Scrolling the page."
            : resolvedAction.target === "back"
              ? "Going back to the previous page."
              : alreadyThere
                ? `You're already on the ${resolvedAction.target.replace("_", " ")} page.`
                : `Opening ${resolvedAction.target.replace("_", " ")}.`;
        const userMsg: ChatMessageOut = {
          id: `local-u-${Date.now()}`,
          role: "user",
          content: text,
          tool_calls: null,
          tool_results: null,
          metadata: null,
          created_at: new Date().toISOString(),
        };
        const botMsg: ChatMessageOut = {
          id: `local-a-${Date.now()}`,
          role: "assistant",
          content: navReply,
          tool_calls: null,
          tool_results: null,
          metadata: null,
          created_at: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, userMsg, botMsg]);
        setLastReply(navReply);
        showSpeechBubble(navReply);
        executeValidatedAction(resolvedAction);
        if (opts?.speakReply) {
          speakText(navReply, { openFollowupAfter: opts.fromVoice });
        } else {
          setVoiceState(voiceEnabledRef.current ? "standby" : "disabled");
        }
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
      setVoiceState("processing");
      setAnimState("understanding");

      const controller = new AbortController();
      abortRef.current = controller;
      const streamTimeoutId = window.setTimeout(() => controller.abort(), 30000);

      let replyAccum = "";
      let pendingNav: ValidatedUIAction | null = null;

      try {
        const sid = await ensureSessionId();
      const restMatch = /^\/restaurants\/(R\d{3})/.exec(pathname || "");
        const ordMatch = /^\/orders\/(ord_[a-zA-Z0-9_-]+)/.exec(pathname || "");
        const dishMatch =
          typeof window !== "undefined"
            ? /[?&]dish=(D\d{4})/.exec(window.location.search)
            : null;
        const appContext = {
          current_route: pathname || "/",
          ...(restMatch ? { restaurant_id: restMatch[1] } : {}),
          ...(dishMatch ? { dish_id: dishMatch[1] } : {}),
          ...(ordMatch ? { order_id: ordMatch[1] } : {}),
        };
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
            } else if (ev.event === "cart_updated" || ev.event === "order_placed") {
              if (typeof window !== "undefined") {
                window.dispatchEvent(
                  new CustomEvent("twiggy:cart-updated", { detail: { type: ev.event, data: ev.data } }),
                );
              }
            } else if (ev.event === "confirmation_required" || ev.event === "order_preview") {
              setAnimState("confirming");
              if (typeof window !== "undefined") {
                window.dispatchEvent(new CustomEvent("twiggy:preview-updated", { detail: ev.data }));
              }
            } else if (ev.event === "text_delta") {
              const d = String(ev.data.delta || "");
              replyAccum += d;
              setStreamingText(replyAccum);
            } else if (ev.event === "message_complete") {
              const finalReply = String(ev.data.reply || replyAccum);
              replyAccum = finalReply;
              setLastReply(finalReply);
              showSpeechBubble(finalReply);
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
              if (typeof window !== "undefined") {
                window.dispatchEvent(
                  new CustomEvent("twiggy:genie-turn-complete", {
                    detail: {
                      source: "floating",
                      sessionId: sid,
                      reply: finalReply,
                      messageId: botMsg.id,
                    },
                  }),
                );
              }
              if (!pendingNav) {
                const localNav = detectLocalNavigationAction(text);
                if (localNav) executeValidatedAction(localNav);
              }
              if (opts?.speakReply) {
                speakText(finalReply, { openFollowupAfter: opts.fromVoice });
              } else {
                if (opts?.fromVoice) openFollowupWindow();
                else setVoiceState(voiceEnabledRef.current ? "standby" : "disabled");
                setAnimState((cur) => (cur === "confirming" ? "confirming" : "success"));
              }
            } else if (ev.event === "error") {
              setError(String(ev.data.message || "Genie encountered an error."));
              setAnimState("error");
              setVoiceState("error");
            }
          },
          controller.signal,
          {
            preferredLanguage: voiceLangRef.current,
            appContext,
          },
        );
      } catch (err) {
        if ((err as Error)?.name !== "AbortError") {
          const msg = err instanceof ApiClientError ? err.message : "Failed to reach Genie.";
          setError(msg);
          setAnimState("error");
          setVoiceState("error");
        }
      } finally {
        window.clearTimeout(streamTimeoutId);
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [ensureSessionId, executeValidatedAction, openFollowupWindow, pathname, pushDiagEvent, showSpeechBubble, speakText, streaming, user],
  );

  sendCommandRef.current = sendCommand;

  const disableHeyGenie = useCallback(() => {
    setVoiceEnabled(false);
    voiceEnabledRef.current = false;
    awaitingFollowupCmdRef.current = false;
    followupWindowActiveRef.current = false;
    fatalErrorRef.current = false;
    recognitionRunningRef.current = false;
    clearVoiceEnabledPreference();
    if (awaitCmdTimerRef.current !== null) {
      window.clearTimeout(awaitCmdTimerRef.current);
      awaitCmdTimerRef.current = null;
    }
    if (followupTimerRef.current !== null) {
      window.clearTimeout(followupTimerRef.current);
      followupTimerRef.current = null;
    }
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      // ignore
    }
    recognitionRef.current = null;
    stopAudioMeter();
    setVoiceState("disabled");
    setAnimState("disabled");
    pushDiagEvent("mic:disabled", {
      recognitionRunning: false,
      followupWindowActive: false,
    });
  }, [pushDiagEvent, stopAudioMeter]);

  const requestMicStream = useCallback(async (): Promise<MediaStream | null> => {
    if (typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        setPermissionDenied(false);
        setDiagnostics((prev) => ({ ...prev, permissionState: "granted" }));
        return stream;
      } catch {
        setPermissionDenied(true);
        setVoiceEnabled(false);
        clearVoiceEnabledPreference();
        setVoiceState("permission_required");
        setAnimState("error");
        setError("Microphone permission was denied. Text commands remain active.");
        pushDiagEvent("mic:permission-denied", { permissionState: "denied", lastError: "not-allowed" });
        return null;
      }
    }
    return null;
  }, [pushDiagEvent]);

  const activateContinuousVadMode = useCallback(() => {
    fatalErrorRef.current = true;
    recognitionRunningRef.current = false;
    try {
      recognitionRef.current?.stop();
    } catch {
      // ignore
    }
    recognitionRef.current = null;

    const ctx = audioCtxRef.current;
    const sampleRate = ctx?.sampleRate ?? 16000;
    continuousVadActiveRef.current = true;
    vadTrackerRef.current = new AdaptiveVadTracker(sampleRate, {
      onSpeechStart: () => {
        if (!voiceEnabledRef.current) return;
        if (followupTimerRef.current !== null) {
          window.clearTimeout(followupTimerRef.current);
          followupTimerRef.current = null;
        }
        if (isSpeakingRef.current) {
          pushDiagEvent("vad:barge-in-start");
          return;
        }
        setVoiceState("listening");
        setAnimState("listening");
        showSpeechBubble("I'm listening...", 2500);
        pushDiagEvent("vad:speech-start");
      },
      onSpeechEnd: (samples, sr) => {
        if (!voiceEnabledRef.current || submittingVoiceRef.current) {
          return;
        }
        const wasSpeaking = isSpeakingRef.current;
        if (wasSpeaking) {
          cancelSpeechPlayback();
        }
        submittingVoiceRef.current = true;
        vadTrackerRef.current?.pause();
        const wavBlob = encodeWav16kMono(samples, sr);
        setVoiceState("processing");
        setAnimState("understanding");
        pushDiagEvent(wasSpeaking ? "vad:barge-in-end" : "vad:speech-end", {
          recognitionEngine: "continuous_vad_gemini",
        });

        void (async () => {
          try {
            const res = await api.transcribeAudio(wavBlob, voiceLangRef.current);
            const rawTranscript = (res.transcript || "").trim();
            if (!rawTranscript || res.uncertain) {
              pushDiagEvent("vad:uncertain-transcript");
              if (wasSpeaking) {
                openFollowupWindow();
              } else {
                showSpeechBubble("I couldn't hear that clearly. Could you repeat it?");
                speakText("I couldn't hear that clearly. Could you repeat it?", {
                  openFollowupAfter: true,
                });
              }
              return;
            }
            const spokenNorm = lastSpokenReplyRef.current
              .toLowerCase()
              .replace(/[^a-z0-9\s]/g, " ")
              .split(/\s+/)
              .filter(Boolean);
            const heardNorm = rawTranscript
              .toLowerCase()
              .replace(/[^a-z0-9\s]/g, " ")
              .split(/\s+/)
              .filter(Boolean);
            if (
              heardNorm.length >= 4 &&
              spokenNorm.length >= 4 &&
              Date.now() - speechEndedAtRef.current < 15000
            ) {
              const spokenSet = new Set(spokenNorm);
              const overlap = heardNorm.filter((w) => spokenSet.has(w)).length;
              if (overlap / heardNorm.length >= 0.65) {
                pushDiagEvent("vad:echo-suppressed");
                openFollowupWindow();
                return;
              }
            }

            const interrupt = parseInterruptionCommand(rawTranscript);
            if (interrupt.isStopListening) {
              disableHeyGenie();
              return;
            }
            if (parseIdleCommand(rawTranscript)) {
              cancelSpeechPlayback();
              abortRef.current?.abort();
              if (followupTimerRef.current !== null) {
                window.clearTimeout(followupTimerRef.current);
                followupTimerRef.current = null;
              }
              vadTrackerRef.current?.pause();
              setVoiceEnabled(false);
              voiceEnabledRef.current = false;
              setVoiceState("standby");
              setAnimState("idle");
              showSpeechBubble("I'm here in standby whenever you need me!", 4000);
              return;
            }
            if (interrupt.isCancelRequest) {
              abortRef.current?.abort();
              showSpeechBubble("Request stopped. What would you like next?");
              openFollowupWindow();
              return;
            }
            if (interrupt.isStopSpeaking && !interrupt.remainingCommand) {
              showSpeechBubble("Stopped. I'm listening...", 3500);
              openFollowupWindow();
              return;
            }

            const parsed = parseWakeTranscript(interrupt.remainingCommand || rawTranscript);
            if (parsed.hasWakeWord && parsed.isStopListening) {
              disableHeyGenie();
              return;
            }
            const cmd = parsed.hasWakeWord && parsed.command
              ? parsed.command
              : interrupt.remainingCommand || rawTranscript;
            const now = Date.now();
            if (
              lastProcessedTranscriptRef.current.text === cmd.toLowerCase() &&
              now - lastProcessedTranscriptRef.current.at < 1500
            ) {
              openFollowupWindow();
              return;
            }
            lastProcessedTranscriptRef.current = { text: cmd.toLowerCase(), at: now };
            setTranscriptDraft(cmd);
            showSpeechBubble(`Heard: "${cmd}"`, 2500);
            pushDiagEvent("vad:transcribed", {
              lastFinalTranscript: cmd,
              wakeWordDetected: parsed.hasWakeWord,
            });
            await sendCommandRef.current(cmd, { speakReply: true, fromVoice: true });
          } catch (err) {
            const isQuota =
              err instanceof ApiClientError && (err.status === 429 || err.code === "PROVIDER_RATE_LIMITED");
            const msg = isQuota
              ? "Voice transcription is temporarily unavailable due to AI quota limits. Please type your command or use Chrome/Edge speech recognition."
              : err instanceof ApiClientError
                ? err.message
                : "Audio transcription failed.";
            setError(msg);
            showSpeechBubble(msg, 4500);
            setVoiceState(isQuota ? (voiceEnabledRef.current ? "standby" : "disabled") : "error");
            setAnimState(isQuota ? "idle" : "error");
            if (!isQuota) openFollowupWindow();
          } finally {
            submittingVoiceRef.current = false;
          }
        })();
      },
    });

    setError(null);
    setVoiceEnabled(true);
    voiceEnabledRef.current = true;
    saveVoicePreferences({ enabled: true, lang: voiceLangRef.current, muted: mutedRef.current });
    pushDiagEvent("vad:continuous-active", {
      recognitionEngine: "continuous_vad_gemini",
      recognitionRunning: true,
      lastError: null,
    });
    openFollowupWindow();
  }, [cancelSpeechPlayback, disableHeyGenie, openFollowupWindow, pushDiagEvent, showSpeechBubble, speakText]);

  const startHandsFreeController = useCallback(
    async (opts?: { persistPref?: boolean }) => {
      if (!userRef.current) {
        return;
      }
      if (recognitionRunningRef.current && (recognitionRef.current || continuousVadActiveRef.current)) {
        return; // Single authoritative instance guard
      }

      setError(null);
      fatalErrorRef.current = false;
      setVoiceState("initializing");

      const stream = await requestMicStream();
      if (!stream) return;
      startAudioMeter(stream);

      const Ctor = getSpeechRecognitionConstructor();
      if (!Ctor) {
        if (user) {
          activateContinuousVadMode();
          return;
        }
        setVoiceState("error");
        setAnimState("error");
        setError("Please sign in to use hands-free Gemini voice conversation, or type commands.");
        return;
      }

      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }

      const rec = new Ctor();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = voiceLangRef.current;
      retryCountRef.current = 0;

      rec.onstart = () => {
        recognitionRunningRef.current = true;
        pushDiagEvent("rec:start", {
          recognitionEngine: "browser_speech",
          recognitionRunning: true,
          lastError: null,
        });
        if (!isSpeakingRef.current && !followupWindowActiveRef.current && !awaitingFollowupCmdRef.current) {
          setVoiceState("standby");
          setAnimState("standby");
        }
      };

      rec.onaudiostart = () => {
        pushDiagEvent("rec:audiostart");
      };
      rec.onspeechstart = () => {
        pushDiagEvent("rec:speechstart");
      };

      rec.onresult = (ev) => {
        retryCountRef.current = 0; // Reset retries on successful recognition
        let interim = "";
        let finalChunk = "";
        for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
          const item = ev.results[i];
          const t = item[0]?.transcript || "";
          if (item.isFinal) finalChunk += ` ${t}`;
          else interim += ` ${t}`;
        }
        if (interim.trim()) {
          setTranscriptDraft(interim.trim());
          pushDiagEvent("rec:interim", { lastInterimTranscript: interim.trim() });
          if (awaitingFollowupCmdRef.current || followupWindowActiveRef.current) {
            setVoiceState("listening");
            setAnimState("listening");
          }
        }
        const finalized = finalChunk.trim();
        if (!finalized) return;

        // While Genie is speaking, only accept explicit barge-in / interruption commands
        if (isSpeakingRef.current) {
          const interrupt = parseInterruptionCommand(finalized);
          if (!interrupt.isStopSpeaking && !interrupt.isStopListening && !interrupt.isCancelRequest) {
            return;
          }
          cancelSpeechPlayback();
          pushDiagEvent("rec:barge-in", { lastFinalTranscript: finalized });
          if (interrupt.isStopListening) {
            disableHeyGenie();
            return;
          }
          if (interrupt.isCancelRequest) {
            abortRef.current?.abort();
            showSpeechBubble("Request stopped. What would you like next?");
            openFollowupWindow();
            return;
          }
          if (!interrupt.remainingCommand) {
            showSpeechBubble("Stopped. I'm listening...", 3500);
            openFollowupWindow();
            return;
          }
          setTranscriptDraft(interrupt.remainingCommand);
          void sendCommandRef.current(interrupt.remainingCommand, { speakReply: true, fromVoice: true });
          return;
        }

        const now = Date.now();
        if (now - speechEndedAtRef.current < 900) {
          pushDiagEvent("voice:post-speech-tail-ignored");
          return;
        }
        const spokenNorm = lastSpokenReplyRef.current
          .toLowerCase()
          .replace(/[^a-z0-9\s]/g, " ")
          .split(/\s+/)
          .filter(Boolean);
        const heardNorm = finalized
          .toLowerCase()
          .replace(/[^a-z0-9\s]/g, " ")
          .split(/\s+/)
          .filter(Boolean);
        if (
          heardNorm.length >= 3 &&
          spokenNorm.length >= 3 &&
          now - speechEndedAtRef.current < 15000
        ) {
          const spokenSet = new Set(spokenNorm);
          const overlap = heardNorm.filter((w) => spokenSet.has(w)).length;
          if (overlap / heardNorm.length >= 0.6) {
            pushDiagEvent("voice:echo-suppressed");
            return;
          }
        }
        if (
          lastProcessedTranscriptRef.current.text === finalized.toLowerCase() &&
          now - lastProcessedTranscriptRef.current.at < 1500
        ) {
          return;
        }
        lastProcessedTranscriptRef.current = { text: finalized.toLowerCase(), at: now };

        const parsed = parseWakeTranscript(finalized);
        pushDiagEvent("rec:final", {
          lastFinalTranscript: finalized,
          wakeWordDetected: parsed.hasWakeWord,
          restartAttempts: 0,
        });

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
            void sendCommandRef.current(parsed.command, { speakReply: true, fromVoice: true });
          } else {
            awaitingFollowupCmdRef.current = true;
            setVoiceState("listening");
            setAnimState("listening");
            speakText("Yes, how can I help?", { openFollowupAfter: false });
            if (awaitCmdTimerRef.current !== null) window.clearTimeout(awaitCmdTimerRef.current);
            awaitCmdTimerRef.current = window.setTimeout(() => {
              awaitingFollowupCmdRef.current = false;
              if (voiceEnabledRef.current && !followupWindowActiveRef.current) {
                setVoiceState("standby");
                setAnimState("standby");
              }
            }, 10_000);
          }
        } else if (awaitingFollowupCmdRef.current || followupWindowActiveRef.current) {
          awaitingFollowupCmdRef.current = false;
          if (awaitCmdTimerRef.current !== null) {
            window.clearTimeout(awaitCmdTimerRef.current);
            awaitCmdTimerRef.current = null;
          }
          setTranscriptDraft(finalized);
          void sendCommandRef.current(finalized, { speakReply: true, fromVoice: true });
        }
      };

      rec.onerror = (ev) => {
        const errCode = ev.error || "unknown";
        pushDiagEvent(`rec:error(${errCode})`, { lastError: errCode });
        if (errCode === "not-allowed" || errCode === "service-not-allowed") {
          fatalErrorRef.current = true;
          setPermissionDenied(true);
          setVoiceEnabled(false);
          clearVoiceEnabledPreference();
          setVoiceState("permission_required");
          setAnimState("error");
          setError("Microphone permission denied or speech service blocked. Use Tap to Speak or text.");
          return;
        }
        if (errCode === "network" || errCode === "service-not-allowed") {
          if (user && voiceEnabledRef.current) {
            activateContinuousVadMode();
            return;
          }
          setVoiceState("recovering");
          setError("Browser speech service network error. Sign in for continuous hands-free Gemini voice.");
        }
        if (errCode !== "no-speech" && errCode !== "aborted") {
          retryCountRef.current += 1;
          setDiagnostics((prev) => ({ ...prev, restartAttempts: retryCountRef.current }));
        }
      };

      rec.onend = () => {
        recognitionRunningRef.current = false;
        pushDiagEvent("rec:end", { recognitionRunning: false });
        if (voiceEnabledRef.current && !isSpeakingRef.current && !fatalErrorRef.current) {
          const backoff = computeBackoffMs(retryCountRef.current);
          if (retryCountRef.current > 0) setVoiceState("recovering");
          safeRestartRecognition(backoff);
        }
      };

      recognitionRef.current = rec;
      setVoiceEnabled(true);
      voiceEnabledRef.current = true;
      if (opts?.persistPref !== false) {
        saveVoicePreferences({ enabled: true, lang: voiceLangRef.current, muted: mutedRef.current });
      }
      setVoiceState("standby");
      setAnimState("standby");
      try {
        rec.start();
      } catch {
        // ignore
      }
    },
    [activateContinuousVadMode, disableHeyGenie, pushDiagEvent, requestMicStream, safeRestartRecognition, speakText, startAudioMeter, user],
  );

  const enableHeyGenie = useCallback(async () => {
    await startHandsFreeController({ persistPref: true });
  }, [startHandsFreeController]);

  // Gemini audio transcription fallback (short intentional clip <= 8s, authenticated, never retained)
  const stopRecordingClip = useCallback(() => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === "recording") {
      mediaRecorderRef.current.stop();
    }
  }, []);

  const tapToSpeak = useCallback(async () => {
    if (recordingClip) {
      stopRecordingClip();
      return;
    }
    const stream = await requestMicStream();
    if (!stream) return;
    startAudioMeter(stream);

    if (typeof MediaRecorder === "undefined") {
      setError("Audio recording is not supported in this browser. Please type your command.");
      return;
    }
    if (!user) {
      setError("Please log in first to use audio transcription, or type a navigation command.");
      return;
    }

    const chunks: Blob[] = [];
    const rec = new MediaRecorder(stream);
    mediaRecorderRef.current = rec;
    setRecordingClip(true);
    setVoiceState("listening");
    setAnimState("listening");
    pushDiagEvent("gemini-audio:record-start", { recognitionEngine: "gemini_audio_fallback" });

    rec.ondataavailable = (ev) => {
      if (ev.data.size > 0) chunks.push(ev.data);
    };
    rec.onstop = async () => {
      setRecordingClip(false);
      if (!voiceEnabledRef.current) stopAudioMeter();
      const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
      if (blob.size < 400) {
        setVoiceState(voiceEnabledRef.current ? "standby" : "disabled");
        setAnimState(voiceEnabledRef.current ? "standby" : "idle");
        return;
      }
      setVoiceState("processing");
      setAnimState("understanding");
      try {
        const res = await api.transcribeAudio(blob, voiceLangRef.current);
        if (res.transcript) {
          setTranscriptDraft(res.transcript);
          pushDiagEvent("gemini-audio:transcribed", { lastFinalTranscript: res.transcript });
          await sendCommandRef.current(res.transcript, { speakReply: true, fromVoice: true });
        } else {
          setVoiceState(voiceEnabledRef.current ? "standby" : "disabled");
          setAnimState(voiceEnabledRef.current ? "standby" : "idle");
        }
      } catch (err) {
        const isQuota =
          err instanceof ApiClientError && (err.status === 429 || err.code === "PROVIDER_RATE_LIMITED");
        const msg = isQuota
          ? "Voice transcription is temporarily unavailable due to AI quota limits. Please type your command or use Chrome/Edge speech recognition."
          : err instanceof ApiClientError
            ? err.message
            : "Audio transcription failed.";
        setError(msg);
        showSpeechBubble(msg, 4500);
        setVoiceState(isQuota ? (voiceEnabledRef.current ? "standby" : "disabled") : "error");
        setAnimState(isQuota ? "idle" : "error");
      }
    };

    rec.start();
    window.setTimeout(() => {
      if (rec.state === "recording") rec.stop();
    }, 8000);
  }, [pushDiagEvent, recordingClip, requestMicStream, startAudioMeter, stopAudioMeter, stopRecordingClip, user]);

  // Hydration-safe capability, voiceschanged, permission & persistent standby restoration
  useEffect(() => {
    const Ctor = getSpeechRecognitionConstructor();
    const hasMicApi = typeof navigator !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
    const supported = Boolean(Ctor) || hasMicApi;
    setVoiceSupported(supported);
    const prefs = loadVoicePreferences();
    setMutedState(prefs.muted);
    mutedRef.current = prefs.muted;
    setVoiceLangState(prefs.lang);
    voiceLangRef.current = prefs.lang;

    setDiagnostics((prev) => ({
      ...prev,
      browserSupported: supported,
      recognitionEngine: supported ? "browser_speech" : "gemini_audio_fallback",
    }));

    const handleVoicesChanged = () => {
      // Trigger voice list refresh for Edge/Chrome async voice loading
      if (isSpeechSynthesisSupported()) {
        window.speechSynthesis.getVoices();
      }
    };
    if (isSpeechSynthesisSupported()) {
      handleVoicesChanged();
      window.speechSynthesis.addEventListener?.("voiceschanged", handleVoicesChanged);
    }

    const handleVisibility = () => {
      if (document.visibilityState === "hidden") {
        try {
          recognitionRef.current?.stop();
        } catch {
          // ignore
        }
      } else if (voiceEnabledRef.current && !isSpeakingRef.current) {
        safeRestartRecognition(300);
      }
    };
    const onPageTurnComplete = (e: Event) => {
      const detail = (e as CustomEvent<{
        source?: string;
        sessionId?: string;
        reply?: string;
        turnAt?: number;
      }>).detail;
      if (!detail || detail.source === "floating") return;
      if (detail.turnAt && detail.turnAt < lastProcessedTranscriptRef.current.at) return;
      if (detail.sessionId) setActiveSessionId(detail.sessionId);
      if (detail.reply) setLastReply(detail.reply);
    };
    window.addEventListener("twiggy:genie-turn-complete", onPageTurnComplete);
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      window.removeEventListener("twiggy:genie-turn-complete", onPageTurnComplete);
      document.removeEventListener("visibilitychange", handleVisibility);
      if (isSpeechSynthesisSupported()) {
        window.speechSynthesis.removeEventListener?.("voiceschanged", handleVoicesChanged);
      }
    };
  }, []);

  // Automatically initialize Genie & restore session/voice context ONLY after authentication
  const prevUserIdRef = useRef<string | null>(null);
  useEffect(() => {
    const curId = user?.id ?? null;
    if (curId && prevUserIdRef.current !== curId) {
      setIsOpen(true);
      setAnimState((cur) => (cur === "disabled" ? "standby" : cur));
      void ensureSessionId().catch(() => {});

      const prefs = loadVoicePreferences();
      const Ctor = getSpeechRecognitionConstructor();
      const hasMicApi =
        typeof navigator !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
      const supported = Boolean(Ctor) || hasMicApi;

      if (prefs.enabled && supported) {
        if (typeof navigator !== "undefined" && navigator.permissions?.query) {
          navigator.permissions
            .query({ name: "microphone" as PermissionName })
            .then((status) => {
              if (!userRef.current) return;
              setDiagnostics((prev) => ({
                ...prev,
                permissionState: status.state as VoiceDiagnostics["permissionState"],
              }));
              if (status.state === "denied") {
                setPermissionDenied(true);
                setVoiceState("permission_required");
              } else if (status.state === "granted") {
                void startHandsFreeController({ persistPref: false });
              } else {
                setVoiceState("permission_required");
              }
            })
            .catch(() => {
              if (userRef.current) setVoiceState("permission_required");
            });
        } else {
          setVoiceState("permission_required");
        }
      }
    } else if (!curId) {
      if (prevUserIdRef.current !== null) {
        disableHeyGenie();
      } else {
        try {
          recognitionRef.current?.stop();
        } catch {
          // ignore
        }
        stopAudioMeter();
        stopSpeaking();
        setVoiceEnabled(false);
        setVoiceState("disabled");
        setAnimState("disabled");
      }
      abortRef.current?.abort();
      setIsOpen(false);
      setActiveSessionId(null);
      setMessages([]);
      setToolTrace([]);
      setStreamingText("");
      setLastReply("");
      setError(null);
      setTranscriptDraft("");
    }
    prevUserIdRef.current = curId;
  }, [
    disableHeyGenie,
    ensureSessionId,
    startHandsFreeController,
    stopAudioMeter,
    stopSpeaking,
    user?.id,
  ]);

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
      stopAudioMeter();
      stopSpeaking();
    };
  }, [stopAudioMeter, stopSpeaking]);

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
        diagnostics,
        recordingClip,
        speechBubble,
        clearSpeechBubble,
        sendCommand,
        enableHeyGenie,
        tapToSpeak,
        stopRecordingClip,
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
