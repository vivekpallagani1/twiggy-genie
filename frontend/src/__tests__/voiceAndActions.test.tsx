import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GenieCharacter } from "@/components/GenieCharacter";
import { detectLocalNavigationAction, validateUIAction } from "@/lib/genieActions";
import { AdaptiveVadTracker, encodeWav16kMono } from "@/lib/vadRecorder";
import {
  clearVoiceEnabledPreference,
  computeBackoffMs,
  loadVoicePreferences,
  parseIdleCommand,
  parseInterruptionCommand,
  parseWakeTranscript,
  sanitizeTextForSpeech,
  saveVoicePreferences,
  shouldRestartRecognition,
} from "@/lib/voice";

describe("Hey Genie wake-word, voice safety, actions, and character states", () => {
  it("parses Hey Genie wake-word variants with inline command, standalone wake, and stop listening", () => {
    expect(parseWakeTranscript("Hey Genie, open my cart")).toEqual({
      hasWakeWord: true,
      command: "open my cart",
      isStopListening: false,
    });
    expect(parseWakeTranscript("Hey, Jeanie. Show my profile")).toEqual({
      hasWakeWord: true,
      command: "Show my profile",
      isStopListening: false,
    });
    expect(parseWakeTranscript("Hey Geni")).toEqual({
      hasWakeWord: true,
      command: "",
      isStopListening: false,
    });
    expect(parseWakeTranscript("Hey Genie, stop listening")).toEqual({
      hasWakeWord: true,
      command: "stop listening",
      isStopListening: true,
    });
    expect(parseWakeTranscript("random background chatter")).toEqual({
      hasWakeWord: false,
      command: "random background chatter",
      isStopListening: false,
    });
    expect(parseInterruptionCommand("Stop")).toEqual({
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: "",
    });
    expect(parseInterruptionCommand("Wait, something cheaper")).toEqual({
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: "something cheaper",
    });
    expect(parseInterruptionCommand("Bas karo")).toEqual({
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: "",
    });
    expect(parseInterruptionCommand("Aapu")).toEqual({
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: "",
    });
    expect(parseInterruptionCommand("Stop listening")).toEqual({
      isStopSpeaking: true,
      isStopListening: true,
      isCancelRequest: false,
      remainingCommand: "",
    });
    expect(parseInterruptionCommand("Cancel that request")).toEqual({
      isStopSpeaking: true,
      isStopListening: false,
      isCancelRequest: true,
      remainingCommand: "",
    });
    expect(parseInterruptionCommand("Cancel my order")).toEqual({
      isStopSpeaking: false,
      isStopListening: false,
      isCancelRequest: false,
      remainingCommand: "Cancel my order",
    });
  });

  it("enforces bounded safe recognition restart rules", () => {
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: false,
        permissionDenied: false,
        fatalError: false,
        alreadyRunning: false,
        retryCount: 0,
      }),
    ).toBe(true);
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: true,
        permissionDenied: false,
        fatalError: false,
        alreadyRunning: false,
        retryCount: 0,
      }),
    ).toBe(false);
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: false,
        permissionDenied: true,
        fatalError: false,
        alreadyRunning: false,
        retryCount: 0,
      }),
    ).toBe(false);
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: false,
        permissionDenied: false,
        fatalError: true,
        alreadyRunning: false,
        retryCount: 0,
      }),
    ).toBe(false);
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: false,
        permissionDenied: false,
        fatalError: false,
        alreadyRunning: true,
        retryCount: 0,
      }),
    ).toBe(false);
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: false,
        permissionDenied: false,
        fatalError: false,
        alreadyRunning: false,
        retryCount: 6,
      }),
    ).toBe(false);
  });

  it("migrates stored non-English voice preferences safely to en-IN", () => {
    window.localStorage.clear();
    expect(loadVoicePreferences().enabled).toBe(false);
    window.localStorage.setItem(
      "twiggy_voice_prefs",
      JSON.stringify({ enabled: true, lang: "te-IN", muted: true }),
    );
    expect(loadVoicePreferences()).toEqual({
      enabled: true,
      lang: "en-IN",
      muted: true,
    });
    saveVoicePreferences({ enabled: true, lang: "en-IN", muted: true });
    clearVoiceEnabledPreference();
    expect(loadVoicePreferences()).toEqual({
      enabled: false,
      lang: "en-IN",
      muted: true,
    });
    expect(computeBackoffMs(0)).toBeGreaterThanOrEqual(400);
    expect(computeBackoffMs(10)).toBeLessThanOrEqual(16000);
  });

  it("sanitizes speech output to avoid speaking raw JSON or internal IDs", () => {
    const out = sanitizeTextForSpeech(
      'Confirmed! {"token":"secret"} Confirmation cnf_123abc for ord_999xyz. Total ₹286.',
    );
    expect(out).not.toContain("secret");
    expect(out).not.toContain("cnf_123abc");
    expect(out).not.toContain("ord_999xyz");
    expect(out).toContain("your confirmation");
    expect(out).toContain("286 rupees");
  });

  it("validates UI actions against allowlisted routes only", () => {
    expect(validateUIAction({ type: "navigate", target: "profile", route: "/profile" })).toEqual({
      type: "navigate",
      target: "profile",
      route: "/profile",
    });
    expect(validateUIAction({ type: "navigate", target: "evil", route: "https://evil.com" })).toBeNull();
    expect(
      validateUIAction({ type: "navigate", target: "restaurants", route: "/restaurants?q=paneer" }),
    ).toEqual({
      type: "navigate",
      target: "restaurants",
      route: "/restaurants?q=paneer",
    });
    expect(
      validateUIAction({ type: "navigate", target: "order_tracking", route: "/orders/ord_123abc" }),
    ).toEqual({
      type: "navigate",
      target: "order_tracking",
      route: "/orders/ord_123abc",
    });
    expect(parseIdleCommand("Go to idle mode")).toBe(true);
    expect(parseIdleCommand("Bye, Genie")).toBe(true);
    expect(parseIdleCommand("Order that")).toBe(false);
    expect(
      validateUIAction({
        type: "navigate",
        target: "restaurant_menu",
        route: "/restaurants/R005?dish=D0101",
      }),
    ).toEqual({
      type: "navigate",
      target: "restaurant_menu",
      route: "/restaurants/R005?dish=D0101",
    });
    expect(detectLocalNavigationAction("Open my cart")).toEqual({
      type: "navigate",
      target: "cart",
      route: "/genie",
    });
    expect(detectLocalNavigationAction("Take me back")).toEqual({
      type: "navigate",
      target: "back",
      route: "__back__",
    });
  });

  it("captures pre-roll + speech and ignores silence/paused frames in AdaptiveVadTracker", () => {
    const captured: Float32Array[] = [];
    const vad = new AdaptiveVadTracker(
      16000,
      { onSpeechEnd: (samples) => captured.push(samples) },
      { preRollMs: 250, minSpeechMs: 200, silenceHangoverMs: 300, startConfirmMs: 100 },
    );

    const quiet = new Float32Array(1600); // 100ms silence
    const loud = new Float32Array(1600).fill(0.15); // 100ms speech

    // Pre-roll quiet + speech + hangover silence
    vad.pushFrame(quiet);
    vad.pushFrame(loud);
    vad.pushFrame(loud);
    vad.pushFrame(loud);
    vad.pushFrame(quiet);
    vad.pushFrame(quiet);
    vad.pushFrame(quiet);
    expect(captured.length).toBe(1);
    expect(captured[0].length).toBeGreaterThan(1600 * 3);

    // Paused VAD must not record Genie's own speech
    vad.pause();
    vad.pushFrame(loud);
    vad.pushFrame(loud);
    vad.pushFrame(loud);
    vad.pushFrame(quiet);
    vad.pushFrame(quiet);
    vad.pushFrame(quiet);
    expect(captured.length).toBe(1);

    const wav = encodeWav16kMono(captured[0], 16000);
    expect(wav.type).toBe("audio/wav");
    expect(wav.size).toBeGreaterThan(44);
  });

  it("renders GenieCharacter across all states and responsive sizes", () => {
    const states = [
      "disabled",
      "idle",
      "standby",
      "wake",
      "listening",
      "followup_listening",
      "understanding",
      "executing",
      "navigating",
      "speaking",
      "clarifying",
      "confirming",
      "success",
      "error",
    ] as const;

    const { rerender } = render(<GenieCharacter state="minimized" />);
    expect(screen.getByLabelText("Minimized Genie Lamp")).toBeTruthy();

    rerender(<GenieCharacter state="standby" size="expanded" audioLevel={50} />);
    expect(screen.getByLabelText("Genie character (standby)").className).toContain("sm:w-[244px]");

    for (const st of states) {
      rerender(<GenieCharacter state={st} mouthOpen={st === "speaking"} size="floating" />);
      expect(screen.getByLabelText(`Genie character (${st})`)).toBeTruthy();
    }
  });
});
