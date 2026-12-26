/**
 * Hands-free "Hey Genie" wake-word parser, persistent voice preferences,
 * voice state machine types, diagnostics, and Web Speech API helpers.
 */

export type VoiceState =
  | "disabled"
  | "initializing"
  | "permission_required"
  | "standby"
  | "wake_detected"
  | "listening"
  | "processing"
  | "executing"
  | "speaking"
  | "followup_listening"
  | "continuous_listening"
  | "inactivity_paused"
  | "recovering"
  | "error";

export type VoiceLanguage = "en-IN";

// Controlled wake-word normalization covering common speech-to-text variants without broad false triggers.
const WAKE_PHRASE_RE = /\b(?:hey|hi|ok(?:ay)?)[\s,.:;!-]*(?:genie|jeanie|geni|jinny|jeeny)\b/i;
const STOP_LISTENING_RE = /\bstop\s+listening\b|\bdisable\s+mic(?:rophone)?\b/i;

const VOICE_PREFS_KEY = "twiggy_voice_prefs";

export interface VoicePreferences {
  enabled: boolean;
  lang: VoiceLanguage;
  muted: boolean;
}

export function loadVoicePreferences(): VoicePreferences {
  const defaults: VoicePreferences = { enabled: false, lang: "en-IN", muted: false };
  if (typeof window === "undefined") return defaults;
  try {
    const raw = window.localStorage.getItem(VOICE_PREFS_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw) as Partial<VoicePreferences>;
    // Migrate any previously stored non-English preference safely to en-IN
    const lang: VoiceLanguage = "en-IN";
    return {
      enabled: Boolean(parsed.enabled),
      lang,
      muted: Boolean(parsed.muted),
    };
  } catch {
    return defaults;
  }
}

export function saveVoicePreferences(prefs: VoicePreferences): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(VOICE_PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage quota errors
  }
}

export function clearVoiceEnabledPreference(): void {
  const cur = loadVoicePreferences();
  saveVoicePreferences({ ...cur, enabled: false });
}

export interface WakeParseResult {
  hasWakeWord: boolean;
  command: string;
  isStopListening: boolean;
}

export interface VoiceDiagnostics {
  browserSupported: boolean;
  permissionState: "unknown" | "prompt" | "granted" | "denied";
  microphoneConnected: boolean;
  audioTrackState: string;
  audioSignalDetected: boolean;
  audioLevel: number;
  recognitionEngine: "browser_speech" | "continuous_vad_gemini" | "gemini_audio_fallback" | "none";
  recognitionRunning: boolean;
  lastRecognitionEvent: string;
  lastInterimTranscript: string;
  lastFinalTranscript: string;
  wakeWordDetected: boolean;
  commandSubmitted: string;
  lastError: string | null;
  speechPlaybackActive: boolean;
  restartAttempts: number;
  followupWindowActive: boolean;
  events: string[];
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
  return text
    .replace(/```[\s\S]*?```/g, "")
    .replace(/\{[\s\S]*?\}/g, "")
    .replace(/\bcnf_[A-Za-z0-9_-]+\b/g, "your confirmation")
    .replace(/\bord_[A-Za-z0-9_-]+\b/g, "your order")
    .replace(/(?:₹|INR|Rs\.?)\s*(\d[\d,]*)/gi, (_m, amt: string) => {
      const cleanNum = amt.replace(/,/g, "");
      return `${cleanNum} ${cleanNum === "1" ? "rupee" : "rupees"}`;
    })
    .replace(/[*_`#]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onstart?: (() => void) | null;
  onaudiostart?: (() => void) | null;
  onspeechstart?: (() => void) | null;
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
  return (
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof SpeechSynthesisUtterance !== "undefined"
  );
}

export function selectPreferredVoice(lang: VoiceLanguage = "en-IN"): SpeechSynthesisVoice | null {
  if (!isSpeechSynthesisSupported()) return null;
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) return null;
  return (
    voices.find((v) => v.lang.toLowerCase() === lang.toLowerCase()) ||
    voices.find((v) => v.lang.toLowerCase() === "en-in") ||
    voices.find((v) => v.lang.toLowerCase().startsWith("en-gb")) ||
    voices.find((v) => v.lang.toLowerCase().startsWith("en")) ||
    voices[0] ||
    null
  );
}

export function shouldRestartRecognition(params: {
  enabled: boolean;
  isPageVisible: boolean;
  isSupported: boolean;
  isSpeaking: boolean;
  permissionDenied: boolean;
  fatalError: boolean;
  alreadyRunning: boolean;
  retryCount: number;
  maxRetries?: number;
}): boolean {
  const maxRetries = params.maxRetries ?? 6;
  return (
    params.enabled &&
    params.isPageVisible &&
    params.isSupported &&
    !params.isSpeaking &&
    !params.permissionDenied &&
    !params.fatalError &&
    !params.alreadyRunning &&
    params.retryCount < maxRetries
  );
}

export function computeBackoffMs(retryCount: number): number {
  return Math.min(16_000, 500 * 2 ** Math.max(0, retryCount));
}

export interface InterruptionParseResult {
  isStopSpeaking: boolean;
  isStopListening: boolean;
  isCancelRequest: boolean;
  remainingCommand: string;
}

const CANCEL_ORDER_GUARD_RE = /\bcancel\s+(?:my\s+|the\s+)?order\b|\border\s+cancel/i;
const CANCEL_REQUEST_RE = /\b(?:cancel|stop|abort)\s+(?:that|this|the)\s+request\b/i;
const BARGE_IN_PREFIX_RE =
  /^\s*(?:(?:hey|hi|ok(?:ay)?)\s+(?:genie|jeanie|geni|jinny)[,\s.:;!-]*)?(?:stop\s+(?:talking|speaking)|stop|wait\s+a\s+second|wait|listen\s+to\s+me|hold\s+on|enough|bas\s+karo|ruko|aapu|aagipo)\b[,\s.:;!-]*/i;

export function parseInterruptionCommand(rawTranscript: string): InterruptionParseResult {
  const cleaned = rawTranscript.trim();
  if (!cleaned) {
    return {
      isStopSpeaking: false,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: "",
    };
  }

  if (STOP_LISTENING_RE.test(cleaned)) {
    return {
      isStopSpeaking: true,
      isStopListening: true,
      isCancelRequest: false,
      remainingCommand: "",
    };
  }

  if (CANCEL_ORDER_GUARD_RE.test(cleaned)) {
    return {
      isStopSpeaking: false,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: cleaned,
    };
  }

  if (CANCEL_REQUEST_RE.test(cleaned)) {
    return {
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: true,
      remainingCommand: "",
    };
  }

  const match = BARGE_IN_PREFIX_RE.exec(cleaned);
  if (match) {
    const rest = cleaned.slice(match[0].length).trim();
    return {
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: rest,
    };
  }

  return {
    isStopSpeaking: false,
    isStopListening: false,
    isCancelRequest: false,
    remainingCommand: cleaned,
  };
}

const IDLE_GOODBYE_RE =
  /^\s*(?:(?:hey|hi|ok(?:ay)?)\s+(?:genie|jeanie|geni)[,\s.:;!-]*)?(?:go\s+to\s+idle(?:\s+mode)?|go\s+idle|bye(?:[,\s]+genie)?|goodbye(?:[,\s]+genie)?|that(?:'s|\s+is)\s+all|thank\s+you,?\s*genie|talk\s+to\s+you\s+later|go\s+to\s+sleep|return\s+to\s+standby)\s*[!.]*$/i;

export function parseIdleCommand(rawTranscript: string): boolean {
  return IDLE_GOODBYE_RE.test(rawTranscript.trim());
}
