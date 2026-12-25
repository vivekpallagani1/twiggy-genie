import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GenieCharacter } from "@/components/GenieCharacter";
import { detectLocalNavigationAction, validateUIAction } from "@/lib/genieActions";
import {
  parseWakeTranscript,
  sanitizeTextForSpeech,
  shouldRestartRecognition,
} from "@/lib/voice";

describe("Hey Genie wake-word, voice safety, actions, and character states", () => {
  it("parses Hey Genie wake-word with inline command, standalone wake, and stop listening", () => {
    expect(parseWakeTranscript("Hey Genie, open my cart")).toEqual({
      hasWakeWord: true,
      command: "open my cart",
      isStopListening: false,
    });
    expect(parseWakeTranscript("hey genie.")).toEqual({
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
  });

  it("enforces bounded safe recognition restart rules", () => {
    expect(
      shouldRestartRecognition({
        enabled: true,
        isPageVisible: true,
        isSupported: true,
        isSpeaking: false,
        permissionDenied: false,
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
        retryCount: 5,
      }),
    ).toBe(false);
  });

  it("sanitizes speech output to avoid speaking raw JSON or internal IDs", () => {
    const out = sanitizeTextForSpeech(
      'Confirmed! {"token":"secret"} Confirmation cnf_123abc for ord_999xyz.',
    );
    expect(out).not.toContain("secret");
    expect(out).not.toContain("cnf_123abc");
    expect(out).not.toContain("ord_999xyz");
    expect(out).toContain("your confirmation");
  });

  it("validates UI actions against allowlisted routes only", () => {
    expect(validateUIAction({ type: "navigate", target: "profile", route: "/profile" })).toEqual({
      type: "navigate",
      target: "profile",
      route: "/profile",
    });
    expect(validateUIAction({ type: "navigate", target: "evil", route: "https://evil.com" })).toBeNull();
    expect(detectLocalNavigationAction("Open my cart")).toEqual({
      type: "navigate",
      target: "cart",
      route: "/genie",
    });
  });

  it("renders GenieCharacter across minimized, idle, listening, and speaking states", () => {
    const { rerender } = render(<GenieCharacter state="minimized" />);
    expect(screen.getByLabelText("Minimized Genie Lamp")).toBeTruthy();

    rerender(<GenieCharacter state="listening" />);
    expect(screen.getByLabelText("Genie character (listening)")).toBeTruthy();

    rerender(<GenieCharacter state="speaking" mouthOpen />);
    expect(screen.getByLabelText("Genie character (speaking)")).toBeTruthy();
  });
});
