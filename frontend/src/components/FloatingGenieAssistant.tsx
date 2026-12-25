"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Loader2,
  Mic,
  MicOff,
  Minimize2,
  RotateCcw,
  Send,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { GenieCharacter } from "@/components/GenieCharacter";
import { useGlobalGenie } from "@/components/GlobalGenieProvider";
import type { VoiceLanguage } from "@/lib/voice";

const VOICE_STATE_LABELS: Record<string, string> = {
  disabled: "Ready (Type or enable Hey Genie)",
  requesting_permission: "Requesting microphone...",
  standby: 'Listening for "Hey Genie"...',
  wake_detected: "Wake word detected!",
  listening: "Listening to your command...",
  transcribing: "Transcribing...",
  understanding: "Understanding your request...",
  executing: "Running Twiggy Genie tools...",
  waiting_clarification: "Waiting for clarification",
  waiting_confirmation: "Confirmation required",
  speaking: "Speaking response...",
  completed: "Done",
  error: "Voice unavailable — text ready",
};

export function FloatingGenieAssistant() {
  const {
    isOpen,
    setIsOpen,
    messages,
    streaming,
    streamingText,
    toolTrace,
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
    sendCommand,
    enableHeyGenie,
    disableHeyGenie,
    stopSpeaking,
    replayLastReply,
    stopStreaming,
  } = useGlobalGenie();

  const [input, setInput] = useState("");
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(
    null,
  );
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (transcriptDraft) {
      setInput(transcriptDraft);
    }
  }, [transcriptDraft]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streamingText, isOpen]);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button, input, select, textarea")) return;
    const rect = e.currentTarget.parentElement?.getBoundingClientRect();
    if (!rect) return;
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
    const maxX = Math.max(8, window.innerWidth - 360);
    const maxY = Math.max(8, window.innerHeight - 120);
    setPos({
      x: Math.min(maxX, Math.max(8, dragRef.current.origX + dx)),
      y: Math.min(maxY, Math.max(8, dragRef.current.origY + dy)),
    });
  };

  const handlePointerUp = () => {
    dragRef.current = null;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = input.trim();
    if (!val || streaming) return;
    setInput("");
    setTranscriptDraft("");
    await sendCommand(val, { speakReply: voiceEnabled && !muted });
  };

  const containerStyle: React.CSSProperties = pos
    ? { left: pos.x, top: pos.y, right: "auto", bottom: "auto" }
    : { right: 16, bottom: 16 };

  if (!isOpen) {
    return (
      <div
        className="fixed z-40 flex flex-col items-end gap-2"
        style={containerStyle}
        data-testid="floating-genie-minimized"
      >
        {voiceEnabled && (
          <div className="rounded-full bg-white/95 border border-brand-orange/40 px-3 py-1 text-xs font-medium text-brand-ink shadow-md flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>{VOICE_STATE_LABELS[voiceState] || "Listening"}</span>
          </div>
        )}
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          aria-label="Open Genie Assistant"
          className="group relative flex items-center gap-2 rounded-full bg-white/95 border-2 border-brand-orange/40 p-1.5 shadow-xl hover:shadow-2xl hover:border-brand-orange transition-all"
        >
          <GenieCharacter state={voiceEnabled ? animState : "minimized"} mouthOpen={mouthOpen} size="sm" />
          <span className="hidden sm:inline pr-2.5 text-sm font-semibold text-brand-ink">
            Ask Genie
          </span>
        </button>
      </div>
    );
  }

  return (
    <aside
      className="fixed z-40 w-[calc(100vw-24px)] sm:w-[370px] max-w-[390px] rounded-3xl border border-brand-border bg-white shadow-2xl overflow-hidden flex flex-col"
      style={{ ...containerStyle, maxHeight: "min(78vh, 560px)" }}
      aria-label="Global Genie Assistant"
      data-testid="floating-genie-open"
    >
      {/* Draggable Header + Character Stage */}
      <div
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        className="cursor-grab active:cursor-grabbing bg-gradient-to-r from-[#FFF5E6] to-orange-50 px-4 py-2.5 border-b border-brand-border flex items-center justify-between gap-2"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <GenieCharacter state={animState} mouthOpen={mouthOpen} size="sm" />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="font-bold text-sm text-brand-ink">Twiggy Genie</span>
              {voiceEnabled && (
                <span
                  className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-medium text-emerald-800"
                  title="Microphone active"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-600 animate-pulse" />
                  Mic On
                </span>
              )}
            </div>
            <p className="text-xs text-brand-muted truncate">
              {VOICE_STATE_LABELS[voiceState] || "Ready"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setMuted(!muted)}
            aria-label={muted ? "Unmute Genie voice" : "Mute Genie voice"}
            title={muted ? "Unmute voice" : "Mute voice"}
            className="rounded-xl p-1.5 text-brand-muted hover:bg-white hover:text-brand-ink"
          >
            {muted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={replayLastReply}
            aria-label="Replay last response"
            title="Replay response"
            className="rounded-xl p-1.5 text-brand-muted hover:bg-white hover:text-brand-ink"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setIsOpen(false)}
            aria-label="Minimize Genie to lamp"
            title="Minimize to lamp"
            className="rounded-xl p-1.5 text-brand-muted hover:bg-white hover:text-brand-ink"
          >
            <Minimize2 className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Unified Voice Controls Bar (No mode switching — voice & text coexist) */}
      <div className="px-3 py-2 bg-[#FFF9F2] border-b border-brand-border flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-1.5">
          {!voiceEnabled ? (
            <button
              type="button"
              onClick={() => void enableHeyGenie()}
              disabled={!voiceSupported}
              className="inline-flex items-center gap-1 rounded-full bg-brand-orange-dark text-white px-2.5 py-1 font-medium hover:opacity-95 disabled:opacity-50"
            >
              <Mic className="w-3.5 h-3.5" />
              {voiceSupported ? "Enable Hey Genie" : "Voice unsupported"}
            </button>
          ) : (
            <button
              type="button"
              onClick={disableHeyGenie}
              className="inline-flex items-center gap-1 rounded-full bg-rose-600 text-white px-2.5 py-1 font-medium hover:bg-rose-700"
            >
              <MicOff className="w-3.5 h-3.5" />
              Stop Listening
            </button>
          )}
          {voiceState === "speaking" && (
            <button
              type="button"
              onClick={stopSpeaking}
              className="inline-flex items-center gap-1 rounded-full border border-brand-border bg-white px-2 py-1 font-medium text-brand-ink hover:bg-orange-50"
            >
              <Square className="w-3 h-3" />
              Stop Speaking
            </button>
          )}
        </div>

        <select
          aria-label="Voice language"
          value={voiceLang}
          onChange={(e) => setVoiceLang(e.target.value as VoiceLanguage)}
          className="rounded-lg border border-brand-border bg-white px-2 py-1 text-xs text-brand-ink"
        >
          <option value="en-IN">English (IN)</option>
          <option value="hi-IN">Hindi / Hinglish</option>
          <option value="te-IN">Telugu / Te-En</option>
        </select>
      </div>

      {/* Messages & Tool Activity */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-3.5 py-3 space-y-2.5 text-sm">
        {messages.length === 0 && !streaming && (
          <div className="rounded-2xl bg-orange-50/70 border border-orange-200/70 p-3 text-xs text-brand-muted space-y-1">
            <p className="font-semibold text-brand-ink">
              Type or say &ldquo;Hey Genie&rdquo; anywhere on Twiggy Genie!
            </p>
            <p>
              Try: &ldquo;Open my cart&rdquo;, &ldquo;300 rupaye ke andar veg food dikhao&rdquo;, or
              &ldquo;Naaku spicy veg food kavali&rdquo;.
            </p>
          </div>
        )}

        {messages.slice(-8).map((m) => (
          <div
            key={m.id}
            className={`rounded-2xl px-3 py-2 text-sm leading-relaxed ${
              m.role === "user"
                ? "ml-8 bg-brand-orange-dark text-white"
                : "mr-6 bg-[#FFF5E6] text-brand-ink border border-brand-border"
            }`}
          >
            {m.content}
          </div>
        ))}

        {toolTrace.length > 0 && streaming && (
          <div className="rounded-xl border border-orange-200 bg-orange-50/60 px-2.5 py-1.5 text-xs text-brand-muted flex items-center gap-2">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-orange-dark" />
            <span>{toolTrace.map((t) => t.tool).join(" → ")}</span>
          </div>
        )}

        {streamingText && (
          <div className="mr-6 rounded-2xl px-3 py-2 text-sm bg-[#FFF5E6] text-brand-ink border border-brand-border">
            {streamingText}
          </div>
        )}

        {error && (
          <div className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-800">
            {error}
          </div>
        )}

        {permissionDenied && (
          <p className="text-[11px] text-brand-muted">
            Microphone access denied. Browser speech recognition is disabled, but text chat works normally.
          </p>
        )}
      </div>

      {/* Unified Text + Voice Composer */}
      <form onSubmit={handleSubmit} className="p-2.5 border-t border-brand-border bg-white flex items-center gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={streaming}
          aria-label="Ask global Genie"
          placeholder='Type or say "Hey Genie..."'
          className="flex-1 rounded-2xl border border-brand-border bg-white px-3 py-2 text-base text-brand-ink placeholder:text-slate-400 focus:border-brand-orange-dark focus:outline-none"
        />
        {streaming ? (
          <button
            type="button"
            onClick={stopStreaming}
            aria-label="Stop response"
            className="rounded-2xl bg-slate-800 text-white p-2.5 hover:bg-slate-700"
          >
            <Square className="w-4 h-4" />
          </button>
        ) : (
          <button
            type="submit"
            disabled={!input.trim()}
            aria-label="Send global Genie message"
            className="rounded-2xl bg-brand-orange-dark text-white p-2.5 hover:opacity-95 disabled:opacity-40"
          >
            <Send className="w-4 h-4" />
          </button>
        )}
      </form>
    </aside>
  );
}
