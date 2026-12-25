"use client";

import React from "react";
import type { GenieAnimationState } from "@/components/GlobalGenieProvider";

interface GenieCharacterProps {
  state: GenieAnimationState;
  mouthOpen?: boolean;
  size?: "sm" | "md";
}

/**
 * Original 2.5D layered SVG + CSS animated Twiggy Genie character and golden magical lamp.
 * Connects facial expressions, blinking, speech-synchronized mouth movement, hand gestures,
 * smoke tail, and lamp emergence directly to live agent/voice state.
 */
export function GenieCharacter({ state, mouthOpen = false, size = "md" }: GenieCharacterProps) {
  const dim = size === "sm" ? 64 : 112;

  if (state === "minimized") {
    return (
      <div
        className="relative flex items-center justify-center select-none"
        style={{ width: dim, height: dim }}
        aria-label="Minimized Genie Lamp"
      >
        <svg viewBox="0 0 120 120" className="w-full h-full drop-shadow-md">
          <defs>
            <linearGradient id="lampGold" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#FDE68A" />
              <stop offset="45%" stopColor="#F59E0B" />
              <stop offset="100%" stopColor="#B45309" />
            </linearGradient>
            <radialGradient id="lampGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#F97316" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#F97316" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="60" cy="62" r="46" fill="url(#lampGlow)" />
          {/* Magical wisp */}
          <path
            d="M84 44 C92 32, 82 22, 90 14"
            fill="none"
            stroke="#FB923C"
            strokeWidth="3"
            strokeLinecap="round"
            className="genie-sparkle"
          />
          {/* Lamp body */}
          <path
            d="M28 70 C28 54, 44 48, 60 48 C76 48, 86 58, 96 50 C102 45, 108 48, 102 56 C94 68, 82 82, 60 82 C40 82, 28 78, 28 70 Z"
            fill="url(#lampGold)"
            stroke="#92400E"
            strokeWidth="2"
          />
          {/* Handle */}
          <path
            d="M30 66 C18 66, 16 50, 28 50 C34 50, 36 56, 34 60"
            fill="none"
            stroke="url(#lampGold)"
            strokeWidth="5"
            strokeLinecap="round"
          />
          {/* Lid + finial */}
          <ellipse cx="58" cy="48" rx="14" ry="5" fill="#FBBF24" stroke="#92400E" strokeWidth="1.5" />
          <circle cx="58" cy="40" r="4" fill="#FDE68A" stroke="#92400E" strokeWidth="1.5" />
          {/* Base */}
          <path
            d="M44 82 L76 82 L82 92 L38 92 Z"
            fill="url(#lampGold)"
            stroke="#92400E"
            strokeWidth="2"
          />
        </svg>
      </div>
    );
  }

  const isSpeaking = state === "speaking";
  const isListening = state === "listening" || state === "wake";
  const isExecuting = state === "executing" || state === "navigating" || state === "confirming";
  const isError = state === "error";
  const isSuccess = state === "success";
  const isClarifying = state === "clarifying" || state === "understanding";

  const bodyAnimClass = isExecuting
    ? "genie-float-active"
    : isListening
      ? "genie-lean"
      : "genie-float";

  return (
    <div
      className={`relative flex items-center justify-center select-none ${bodyAnimClass}`}
      style={{ width: dim, height: dim }}
      data-genie-state={state}
      aria-label={`Genie character (${state})`}
    >
      <svg viewBox="0 0 140 140" className="w-full h-full drop-shadow-lg overflow-visible">
        <defs>
          <radialGradient id="auraGrad" cx="50%" cy="45%" r="50%">
            <stop offset="0%" stopColor="#FB923C" stopOpacity="0.4" />
            <stop offset="100%" stopColor="#F97316" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="skinGrad" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#FDBA74" />
            <stop offset="100%" stopColor="#EA580C" />
          </linearGradient>
          <linearGradient id="tunicGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FB923C" />
            <stop offset="60%" stopColor="#EA580C" />
            <stop offset="100%" stopColor="#C2410C" />
          </linearGradient>
          <linearGradient id="goldTrim" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#FDE68A" />
            <stop offset="50%" stopColor="#F59E0B" />
            <stop offset="100%" stopColor="#D97706" />
          </linearGradient>
          <linearGradient id="smokeTail" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#FDBA74" stopOpacity="0.95" />
            <stop offset="100%" stopColor="#FDE68A" stopOpacity="0.2" />
          </linearGradient>
        </defs>

        {/* Magical Aura */}
        <circle cx="70" cy="68" r="62" fill="url(#auraGrad)" />

        {/* Sparkle particles */}
        {(isExecuting || isSuccess || isListening) && (
          <g className="genie-sparkle">
            <path d="M22 34 L25 26 L28 34 L36 37 L28 40 L25 48 L22 40 L14 37 Z" fill="#FBBF24" />
            <path d="M112 28 L114 22 L116 28 L122 30 L116 32 L114 38 L112 32 L106 30 Z" fill="#FDE68A" />
            <circle cx="118" cy="78" r="3" fill="#FB923C" />
          </g>
        )}

        {/* Magical Smoke Tail */}
        <path
          d="M52 104 C50 118, 84 122, 74 134 C66 138, 86 132, 92 122 C96 114, 88 106, 88 102 Z"
          fill="url(#smokeTail)"
        />

        {/* Torso / Golden-Orange Tunic */}
        <path
          d="M44 74 C44 64, 96 64, 96 74 L90 106 C80 110, 60 110, 50 106 Z"
          fill="url(#tunicGrad)"
          stroke="#9A3412"
          strokeWidth="1.5"
        />
        {/* Golden Sash */}
        <path d="M48 96 Q70 103 92 96 L90 104 Q70 110 50 104 Z" fill="url(#goldTrim)" />

        {/* Left Arm + Golden Cuff + Hand */}
        <g className={isExecuting || state === "wake" ? "genie-hand-wave" : ""}>
          <path
            d="M46 74 C32 78, 26 88, 30 96"
            fill="none"
            stroke="url(#skinGrad)"
            strokeWidth="10"
            strokeLinecap="round"
          />
          <rect x="24" y="88" width="11" height="5" rx="2" fill="url(#goldTrim)" transform="rotate(-25 29 90)" />
          <circle cx="27" cy="97" r="5.5" fill="#FDBA74" stroke="#C2410C" strokeWidth="1" />
        </g>

        {/* Right Arm + Golden Cuff + Hand */}
        <g className={isSpeaking || isExecuting ? "genie-hand-gesture" : ""}>
          <path
            d="M94 74 C108 76, 114 84, 112 92"
            fill="none"
            stroke="url(#skinGrad)"
            strokeWidth="10"
            strokeLinecap="round"
          />
          <rect x="106" y="86" width="11" height="5" rx="2" fill="url(#goldTrim)" transform="rotate(20 111 88)" />
          <circle cx="113" cy="94" r="5.5" fill="#FDBA74" stroke="#C2410C" strokeWidth="1" />
        </g>

        {/* Head */}
        <g transform={isClarifying ? "rotate(-4 70 46)" : isListening ? "rotate(4 70 46)" : ""}>
          {/* Ears */}
          <ellipse cx="47" cy="48" rx="4" ry="7" fill="#FB923C" />
          <ellipse cx="93" cy="48" rx="4" ry="7" fill="#FB923C" />
          {/* Face */}
          <ellipse cx="70" cy="47" rx="21" ry="23" fill="url(#skinGrad)" stroke="#C2410C" strokeWidth="1.2" />

          {/* Ornate Turban */}
          <path
            d="M46 36 C46 18, 94 18, 94 36 C86 30, 54 30, 46 36 Z"
            fill="url(#tunicGrad)"
            stroke="#9A3412"
            strokeWidth="1.5"
          />
          <path d="M47 34 Q70 28 93 34" fill="none" stroke="url(#goldTrim)" strokeWidth="4" strokeLinecap="round" />
          <circle cx="70" cy="24" r="4.5" fill="#FDE68A" stroke="#B45309" strokeWidth="1.2" />

          {/* Eyebrows */}
          <path
            d={isError ? "M56 39 Q61 42 65 40" : isClarifying ? "M56 38 Q61 34 65 38" : "M56 39 Q61 36 65 39"}
            fill="none"
            stroke="#431407"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <path
            d={isError ? "M75 40 Q79 42 84 39" : "M75 39 Q79 36 84 39"}
            fill="none"
            stroke="#431407"
            strokeWidth="2.2"
            strokeLinecap="round"
          />

          {/* Eyes (with blinking) */}
          <g className="genie-blink">
            <ellipse cx="61" cy="45" rx="3.5" ry="4" fill="#FFFFFF" />
            <circle cx="61.5" cy="45" r="2.1" fill="#1E293B" />
            <circle cx="62.2" cy="44.2" r="0.8" fill="#FFFFFF" />

            <ellipse cx="79" cy="45" rx="3.5" ry="4" fill="#FFFFFF" />
            <circle cx="79.5" cy="45" r="2.1" fill="#1E293B" />
            <circle cx="80.2" cy="44.2" r="0.8" fill="#FFFFFF" />
          </g>

          {/* Nose */}
          <path d="M70 46 Q72 51 69 53" fill="none" stroke="#9A3412" strokeWidth="1.6" strokeLinecap="round" />

          {/* Mouth (speech-synced or expression-driven) */}
          {isSpeaking && mouthOpen ? (
            <ellipse cx="70" cy="58" rx="6" ry="4.2" fill="#7C2D12" />
          ) : isError ? (
            <path d="M63 60 Q70 55 77 60" fill="none" stroke="#7C2D12" strokeWidth="2.2" strokeLinecap="round" />
          ) : isClarifying ? (
            <circle cx="70" cy="58" r="2.8" fill="#7C2D12" />
          ) : (
            <path
              d={isSuccess || state === "wake" ? "M61 56 Q70 65 79 56" : "M63 57 Q70 62 77 57"}
              fill="none"
              stroke="#7C2D12"
              strokeWidth="2.2"
              strokeLinecap="round"
            />
          )}
        </g>
      </svg>
    </div>
  );
}
