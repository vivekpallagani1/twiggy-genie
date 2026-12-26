"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import {
  MessageSquare,
  Mic,
  MicOff,
  Minimize2,
  Settings,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { GenieCharacter } from "@/components/GenieCharacter";
import { useGlobalGenie } from "@/components/GlobalGenieProvider";

const VOICE_STATUS_BADGES: Record<string, string> = {
  initializing: "Starting mic...",
  permission_required: "Resume listening",
  standby: 'Say "Hey Genie"',
  wake_detected: "Listening...",
  listening: "I'm listening",
  continuous_listening: "I'm listening",
  inactivity_paused: "Paused",
  processing: "Thinking...",
  executing: "Finding food...",
  speaking: "Speaking",
  followup_listening: "Anything else?",
  recovering: "Connecting...",
  error: "Try again",
};

/**
 * Character-only floating Genie assistant with temporary speech bubbles,
 * compact voice/mute/minimize controls, and a link to the dedicated /genie chat history.
 */
export function FloatingGenieAssistant() {
  const { user } = useAuth();
  const {
    isOpen,
    setIsOpen,
    streaming,
    voiceState,
    voiceSupported,
    voiceEnabled,
    muted,
    setMuted,
    mouthOpen,
    animState,
    diagnostics,
    recordingClip,
    speechBubble,
    clearSpeechBubble,
    enableHeyGenie,
    tapToSpeak,
    stopRecordingClip,
    disableHeyGenie,
  } = useGlobalGenie();

  const [showSettings, setShowSettings] = useState(false);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(
    null,
  );

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button, a, select, input")) return;
    const rect = e.currentTarget.getBoundingClientRect();
    dragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: rect.left,
      origY: rect.top,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    const maxX = Math.max(8, window.innerWidth - 220);
    const maxY = Math.max(8, window.innerHeight - 220);
    setPos({
      x: Math.min(maxX, Math.max(8, dragRef.current.origX + dx)),
      y: Math.min(maxY, Math.max(8, dragRef.current.origY + dy)),
    });
  };

  const handlePointerUp = () => {
    dragRef.current = null;
  };

  const containerClassPos = pos ? "" : "right-3 bottom-[76px] md:right-4 md:bottom-4";
  const containerStyle: React.CSSProperties | undefined = pos
    ? { left: pos.x, top: pos.y, right: "auto", bottom: "auto" }
    : undefined;

  if (!user) {
    return null;
  }

  // Minimized golden lamp state
  if (!isOpen && !voiceEnabled) {
    return (
      <div
        className={`fixed z-40 flex flex-col items-end gap-2 ${containerClassPos}`}
        style={containerStyle}
        data-testid="floating-genie-minimized"
      >
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          aria-label="Restore Genie Assistant"
          title="Ask Genie"
          className="group relative flex items-center justify-center rounded-full bg-white/95 border-2 border-brand-orange/45 p-1.5 shadow-xl hover:shadow-2xl hover:border-brand-orange transition-all"
        >
          <GenieCharacter state="minimized" size="sm" />
        </button>
      </div>
    );
  }

  const statusLabel = VOICE_STATUS_BADGES[voiceState];

  return (
    <div
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      className={`fixed z-40 flex flex-col items-end gap-1.5 cursor-grab active:cursor-grabbing select-none ${containerClassPos}`}
      style={containerStyle}
      aria-label="Floating Genie Character"
      data-testid="floating-genie-character"
    >
      {/* Temporary auto-expiring speech bubble (never a persistent chat panel) */}
      {speechBubble && (
        <div
          role="status"
          className="relative max-w-[260px] sm:max-w-[300px] rounded-2xl border border-orange-200 bg-white/95 px-3.5 py-2 pr-7 text-xs sm:text-sm font-medium text-brand-ink shadow-xl backdrop-blur-sm"
        >
          <p className="leading-snug">{speechBubble}</p>
          <button
            type="button"
            onClick={clearSpeechBubble}
            aria-label="Dismiss speech bubble"
            className="absolute right-1.5 top-1.5 rounded-full p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Compact Voice Status Indicator */}
      {(voiceEnabled || (statusLabel && voiceState !== "disabled")) && (
        <div className="rounded-full bg-white/95 border border-sky-300/70 px-2.5 py-0.5 text-[11px] font-medium text-brand-ink shadow-sm flex items-center gap-1.5">
          <span
            className={`h-2 w-2 rounded-full ${
              voiceEnabled ? "bg-emerald-500 animate-pulse" : "bg-amber-500"
            }`}
          />
          <span>{statusLabel || "I'm listening"}</span>
        </div>
      )}

      {/* Enlarged Animated Blue Genie Character Only */}
      <div className="relative overflow-visible">
        <GenieCharacter
          state={animState}
          mouthOpen={mouthOpen}
          audioLevel={diagnostics.audioLevel}
          size="floating"
        />
      </div>

      {/* Minimal Floating Control Pill */}
      <div className="flex items-center gap-1 rounded-full bg-white/95 border border-brand-border px-2 py-1 shadow-lg backdrop-blur-sm">
        {!voiceEnabled ? (
          <button
            type="button"
            onClick={() => void enableHeyGenie()}
            disabled={!voiceSupported}
            aria-label={
              voiceState === "permission_required" || voiceState === "inactivity_paused"
                ? "Resume Listening"
                : "Start Hands-Free Genie"
            }
            title={
              voiceState === "permission_required" || voiceState === "inactivity_paused"
                ? "Resume Listening"
                : "Start Hands-Free Voice"
            }
            className="inline-flex items-center gap-1 rounded-full bg-brand-orange-dark text-white px-2.5 py-1 text-xs font-semibold hover:opacity-95 disabled:opacity-50"
          >
            <Mic className="w-3.5 h-3.5" />
            <span>
              {voiceState === "permission_required" || voiceState === "inactivity_paused"
                ? "Resume"
                : "Talk"}
            </span>
          </button>
        ) : (
          <button
            type="button"
            onClick={disableHeyGenie}
            aria-label="Stop Listening"
            title="Stop Listening"
            className="inline-flex items-center gap-1 rounded-full bg-rose-600 text-white px-2.5 py-1 text-xs font-semibold hover:bg-rose-700"
          >
            <MicOff className="w-3.5 h-3.5" />
            <span>Stop</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => setMuted(!muted)}
          aria-label={muted ? "Unmute Genie voice" : "Mute Genie voice"}
          title={muted ? "Unmute voice" : "Mute voice"}
          className="rounded-full p-1.5 text-brand-muted hover:bg-orange-50 hover:text-brand-ink"
        >
          {muted ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
        </button>

        <Link
          href="/genie"
          aria-label="Open Genie chat and history"
          title="Chat & History"
          className="rounded-full p-1.5 text-brand-muted hover:bg-orange-50 hover:text-brand-ink"
        >
          <MessageSquare className="w-3.5 h-3.5" />
        </Link>

        <button
          type="button"
          onClick={() => setShowSettings((v) => !v)}
          aria-label="Voice settings"
          title="Voice settings"
          className="rounded-full p-1.5 text-brand-muted hover:bg-orange-50 hover:text-brand-ink"
        >
          <Settings className="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          onClick={() => {
            if (voiceEnabled) disableHeyGenie();
            setIsOpen(false);
          }}
          aria-label="Minimize Genie to lamp"
          title="Minimize to lamp"
          className="rounded-full p-1.5 text-brand-muted hover:bg-orange-50 hover:text-brand-ink"
        >
          <Minimize2 className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Compact Optional Settings Popover */}
      {showSettings && (
        <div className="w-60 rounded-2xl border border-brand-border bg-white p-3 shadow-xl text-xs space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-brand-ink">Voice Settings</span>
            <button
              type="button"
              onClick={() => setShowSettings(false)}
              aria-label="Close voice settings"
              className="text-slate-400 hover:text-slate-700"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          <p className="text-[11px] text-brand-muted">
            Voice language: <strong className="text-brand-ink">English (India)</strong>
          </p>
          <button
            type="button"
            onClick={() => (recordingClip ? stopRecordingClip() : void tapToSpeak())}
            disabled={streaming}
            className="w-full inline-flex items-center justify-center gap-1 rounded-full border border-brand-border bg-orange-50/70 px-2.5 py-1 text-[11px] font-medium text-brand-ink hover:bg-orange-100 disabled:opacity-45"
          >
            <Mic className="w-3 h-3 text-brand-orange-dark" />
            {recordingClip ? "Stop & Send" : "Tap to Speak (Fallback)"}
          </button>
        </div>
      )}
    </div>
  );
}
