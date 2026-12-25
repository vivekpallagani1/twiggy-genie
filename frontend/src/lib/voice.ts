/**
 * Hands-free "Hey Genie" wake-word parser, voice state machine types,
 * and safe Web Speech API helpers (recognition + synthesis).
 */

export type VoiceState =
  | "disabled"
  | "requesting_permission"
  | "standby"
  | "wake_detected"
  | "listening"
  | "transcribing"
  | "understanding"
  | "executing"
  | "waiting_clarification"
  | "waiting_confirmation"
  | "speaking"
  | "completed"
  | "error";

export type VoiceLanguage = "en-IN" | "hi-IN" | "te-IN";

const WAKE_PHRASE_RE = /\bhey[\s,.:;!-]*genie\b/i;
const STOP_LISTENING_RE = /\bstop\s+listening\b|\bdisable\s+mic(?:rophone)?\b/i;

export interface WakeParseResult {
  hasWakeWord: boolean;
  command: string;
  isStopListening: boolean;
}

export function parseWakeTranscript(rawTranscript: string): WakeParseResult {
  const cleaned = rawTranscript.trim();
  if (!cleaned) {
    return { hasWakeWord: false, command: "", isStopListening: false };
  }
  const match = WAKE_PHRASE_RE.exec(cleaned);
  if (!match) {
    return { hasWakeWord: false, command: cleaned, isStopListening: false };
  }
  const after = cleaned
    .slice(match.index + match[0].length)
    .replace(/^[\s,.:;!?-]+/, "")
    .trim();
  return {
    hasWakeWord: true,
    command: after,
    isStopListening: STOP_LISTENING_RE.test(after),
  };
}

export function sanitizeTextForSpeech(text: string): string {
  // Never speak raw JSON blocks, confirmation IDs, or long technical tokens.
  return text
    .replace(/```[\s\S]*?```/g, "")
    .replace(/\{[\s\S]*?\}/g, "")
    .replace(/\bcnf_[A-Za-z0-9_-]+\b/g, "your confirmation")
    .replace(/\bord_[A-Za-z0-9_-]+\b/g, "your order")
    .replace(/[*_`#]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort?: () => void;
}

export interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
}

export function getSpeechRecognitionConstructor(): (new () => SpeechRecognitionLike) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
}

export function shouldRestartRecognition(params: {
  enabled: boolean;
  isPageVisible: boolean;
  isSupported: boolean;
  isSpeaking: boolean;
  permissionDenied: boolean;
  retryCount: number;
  maxRetries?: number;
}): boolean {
  const maxRetries = params.maxRetries ?? 5;
  return (
    params.enabled &&
    params.isPageVisible &&
    params.isSupported &&
    !params.isSpeaking &&
    !params.permissionDenied &&
    params.retryCount < maxRetries
  );
}
