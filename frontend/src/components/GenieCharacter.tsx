"use client";

import React from "react";
import type { GenieAnimationState } from "@/components/GlobalGenieProvider";

interface GenieCharacterProps {
  state: GenieAnimationState;
  mouthOpen?: boolean;
  audioLevel?: number;
  size?: "sm" | "md" | "floating" | "expanded";
}

const SIZE_CLASSES: Record<NonNullable<GenieCharacterProps["size"]>, string> = {
  sm: "w-14 h-14 sm:w-16 sm:h-16",
  md: "w-24 h-24 sm:w-28 sm:h-28",
  floating: "w-20 h-20 sm:w-44 sm:h-44",
  expanded: "w-[168px] h-[168px] sm:w-[244px] sm:h-[244px]",
};

/**
 * Original 2.5D layered SVG + CSS animated Blue Magical Genie character & golden lamp.
 * Features blue skin shading, black hair topknot, dark eyebrows, small beard & moustache,
 * pointed ears, red/maroon waistcoat with golden trim, golden wrist cuffs & waist sash,
 * curved blue magical tail, ornate golden lamp, and state-driven pose/expression animations.
 */
export function GenieCharacter({
  state,
  mouthOpen = false,
  audioLevel = 0,
  size = "md",
}: GenieCharacterProps) {
  const sizeClass = SIZE_CLASSES[size];

  if (state === "minimized") {
    return (
      <div
        className={`relative flex items-center justify-center select-none ${SIZE_CLASSES.sm}`}
        data-genie-state="minimized"
        aria-label="Minimized Genie Lamp"
      >
        <svg viewBox="0 0 120 120" className="w-full h-full drop-shadow-md">
          <defs>
            <linearGradient id="lampGold" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#FEF08A" />
              <stop offset="45%" stopColor="#F59E0B" />
              <stop offset="100%" stopColor="#B45309" />
            </linearGradient>
            <radialGradient id="lampGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#F97316" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="60" cy="62" r="46" fill="url(#lampGlow)" />
          <path
            d="M84 44 C92 32, 82 22, 90 14"
            fill="none"
            stroke="#38BDF8"
            strokeWidth="3.2"
            strokeLinecap="round"
            className="genie-sparkle"
          />
          <path
            d="M28 70 C28 54, 44 48, 60 48 C76 48, 86 58, 96 50 C102 45, 108 48, 102 56 C94 68, 82 82, 60 82 C40 82, 28 78, 28 70 Z"
            fill="url(#lampGold)"
            stroke="#92400E"
            strokeWidth="2"
          />
          <path
            d="M30 66 C18 66, 16 50, 28 50 C34 50, 36 56, 34 60"
            fill="none"
            stroke="url(#lampGold)"
            strokeWidth="5"
            strokeLinecap="round"
          />
          <ellipse cx="58" cy="48" rx="14" ry="5" fill="#FBBF24" stroke="#92400E" strokeWidth="1.5" />
          <circle cx="58" cy="40" r="4" fill="#FDE68A" stroke="#92400E" strokeWidth="1.5" />
          <path d="M44 82 L76 82 L82 92 L38 92 Z" fill="url(#lampGold)" stroke="#92400E" strokeWidth="2" />
        </svg>
      </div>
    );
  }

  const isDisabled = state === "disabled";
  const isWake = state === "wake";
  const isListening = state === "listening" || state === "followup_listening";
  const isUnderstanding = state === "understanding";
  const isExecuting = state === "executing";
  const isNavigating = state === "navigating";
  const isSpeaking = state === "speaking";
  const isClarifying = state === "clarifying";
  const isConfirming = state === "confirming";
  const isSuccess = state === "success";
  const isError = state === "error";

  const bodyAnimClass = isDisabled
    ? "opacity-85"
    : isExecuting || isNavigating
      ? "genie-float-active"
      : isListening
        ? "genie-lean"
        : "genie-float";

  const ringRadius = isListening ? 56 + Math.min(14, Math.round(audioLevel * 0.14)) : 56;

  return (
    <div
      className={`relative flex items-center justify-center select-none overflow-visible ${sizeClass} ${bodyAnimClass}`}
      data-genie-state={state}
      aria-label={`Genie character (${state})`}
    >
      <svg viewBox="-6 -8 162 162" className="w-full h-full drop-shadow-lg overflow-visible">
        <defs>
          <radialGradient id="blueAura" cx="50%" cy="45%" r="52%">
            <stop offset="0%" stopColor={isDisabled ? "#94A3B8" : "#38BDF8"} stopOpacity="0.38" />
            <stop offset="100%" stopColor="#0284C7" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="blueSkin" cx="42%" cy="35%" r="65%">
            <stop offset="0%" stopColor="#7DD3FC" />
            <stop offset="55%" stopColor="#0EA5E9" />
            <stop offset="100%" stopColor="#0369A1" />
          </radialGradient>
          <linearGradient id="waistcoatRed" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#DC2626" />
            <stop offset="60%" stopColor="#991B1B" />
            <stop offset="100%" stopColor="#7F1D1D" />
          </linearGradient>
          <linearGradient id="goldMetal" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FEF08A" />
            <stop offset="50%" stopColor="#F59E0B" />
            <stop offset="100%" stopColor="#B45309" />
          </linearGradient>
          <linearGradient id="blueTailGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#0EA5E9" />
            <stop offset="70%" stopColor="#38BDF8" stopOpacity="0.8" />
            <stop offset="100%" stopColor="#BAE6FD" stopOpacity="0.25" />
          </linearGradient>
        </defs>

        {/* Magical Aura + Real Audio-Reactive Listening Waveform Ring */}
        <circle cx="75" cy="70" r="64" fill="url(#blueAura)" />
        {isListening && (
          <circle
            cx="75"
            cy="70"
            r={ringRadius}
            fill="none"
            stroke="#38BDF8"
            strokeOpacity={audioLevel > 4 ? 0.65 : 0.25}
            strokeWidth={audioLevel > 4 ? 2.8 : 1.5}
            strokeDasharray="6 4"
          />
        )}

        {/* Sparkle Particles */}
        {(isExecuting || isSuccess || isWake || isListening || isUnderstanding || isNavigating) && (
          <g className="genie-sparkle">
            <path d="M22 32 L25 24 L28 32 L36 35 L28 38 L25 46 L22 38 L14 35 Z" fill="#FBBF24" />
            <path d="M122 26 L124 20 L126 26 L132 28 L126 30 L124 36 L122 30 L116 28 Z" fill="#FDE68A" />
            <circle cx="126" cy="78" r="3" fill="#38BDF8" />
          </g>
        )}

        {/* Small Golden Lamp at tail base */}
        <g transform="translate(88, 114) scale(0.45)">
          <path
            d="M10 34 C10 18, 28 12, 46 12 C64 12, 74 22, 84 14 C90 9, 96 12, 90 20 C82 32, 70 46, 46 46 C26 46, 10 42, 10 34 Z"
            fill="url(#goldMetal)"
            stroke="#78350F"
            strokeWidth="2.5"
          />
          <path d="M30 46 L62 46 L68 56 L24 56 Z" fill="url(#goldMetal)" stroke="#78350F" strokeWidth="2.5" />
        </g>

        {/* Curved Blue Magical Tail */}
        <path
          d="M58 104 C54 118, 74 134, 96 124 C108 118, 104 106, 94 112 C86 116, 86 106, 90 100 Z"
          fill="url(#blueTailGrad)"
          className={isDisabled ? "" : "genie-tail-sway"}
        />

        {/* Upper Body + Red/Maroon Waistcoat + Gold Trim */}
        <path
          d="M46 72 C46 62, 104 62, 104 72 L96 104 C84 109, 66 109, 54 104 Z"
          fill="url(#waistcoatRed)"
          stroke="#450A0A"
          strokeWidth="1.6"
        />
        {/* Open chest V + gold trim */}
        <path d="M62 67 L75 88 L88 67 Z" fill="url(#blueSkin)" />
        <path d="M61 67 L75 90 L89 67" fill="none" stroke="url(#goldMetal)" strokeWidth="2.6" strokeLinejoin="round" />

        {/* Golden Waist Sash */}
        <path d="M52 96 Q75 103 98 96 L96 105 Q75 112 54 105 Z" fill="url(#goldMetal)" stroke="#92400E" strokeWidth="1" />

        {/* Left Arm + Golden Wrist Cuff + Expressive Hand */}
        <g
          className={
            isWake
              ? "genie-hand-wave"
              : isListening
                ? "genie-hand-to-ear"
                : isExecuting
                  ? "genie-hand-wave"
                  : ""
          }
        >
          <path
            d="M48 74 C32 76, 24 84, 28 94"
            fill="none"
            stroke="url(#blueSkin)"
            strokeWidth="10"
            strokeLinecap="round"
          />
          <rect x="22" y="86" width="11" height="5.5" rx="2" fill="url(#goldMetal)" transform="rotate(-25 27 89)" />
          <circle cx="25" cy="96" r="5.8" fill="#38BDF8" stroke="#0369A1" strokeWidth="1.2" />
        </g>

        {/* Right Arm + Golden Wrist Cuff + Expressive Hand */}
        <g
          className={
            isUnderstanding
              ? "genie-hand-to-chin"
              : isSpeaking || isExecuting || isConfirming || isNavigating || isClarifying
                ? "genie-hand-gesture"
                : isSuccess
                  ? "genie-thumbs-up"
                  : ""
          }
        >
          <path
            d="M102 74 C116 74, 124 82, 120 92"
            fill="none"
            stroke="url(#blueSkin)"
            strokeWidth="10"
            strokeLinecap="round"
          />
          <rect x="114" y="84" width="11" height="5.5" rx="2" fill="url(#goldMetal)" transform="rotate(20 119 87)" />
          <circle cx="121" cy="94" r="5.8" fill="#38BDF8" stroke="#0369A1" strokeWidth="1.2" />
        </g>

        {/* Head Group */}
        <g
          transform={
            isClarifying || isListening
              ? "rotate(-5 75 46)"
              : isUnderstanding
                ? "rotate(3 75 46)"
                : ""
          }
        >
          {/* Pointed Ears + Gold Earring */}
          <path d="M51 44 L41 39 L49 54 Z" fill="url(#blueSkin)" stroke="#0369A1" strokeWidth="1" />
          <path d="M99 44 L109 39 L101 54 Z" fill="url(#blueSkin)" stroke="#0369A1" strokeWidth="1" />
          <circle cx="46" cy="53" r="2.6" fill="none" stroke="#FBBF24" strokeWidth="1.6" />

          {/* Black Hair Topknot / Ponytail */}
          <path
            d="M72 18 C64 4, 88 2, 84 16 C81 22, 74 22, 72 18 Z"
            fill="#0F172A"
            stroke="#020617"
            strokeWidth="1.2"
          />
          <rect x="70" y="19" width="10" height="4" rx="2" fill="url(#goldMetal)" />

          {/* Face */}
          <ellipse cx="75" cy="46" rx="22" ry="24" fill="url(#blueSkin)" stroke="#0369A1" strokeWidth="1.4" />
          {/* Hairline */}
          <path d="M54 36 C60 22, 90 22, 96 36 C86 28, 64 28, 54 36 Z" fill="#0F172A" />

          {/* Dark Expressive Eyebrows */}
          <path
            d={
              isError
                ? "M59 38 Q64 41 69 39"
                : isClarifying || isUnderstanding
                  ? "M59 37 Q64 33 69 37"
                  : isWake
                    ? "M59 35 Q64 31 69 35"
                    : "M59 38 Q64 35 69 38"
            }
            fill="none"
            stroke="#0F172A"
            strokeWidth="2.5"
            strokeLinecap="round"
          />
          <path
            d={
              isError
                ? "M81 39 Q86 41 91 38"
                : isWake
                  ? "M81 35 Q86 31 91 35"
                  : "M81 38 Q86 35 91 38"
            }
            fill="none"
            stroke="#0F172A"
            strokeWidth="2.5"
            strokeLinecap="round"
          />

          {/* Large Expressive Eyes + Blinking Eyelids */}
          <g className={isDisabled ? "" : "genie-blink"}>
            <ellipse cx="65" cy="45" rx="4.4" ry={isWake ? 5.2 : 4.6} fill="#FFFFFF" />
            <circle cx="65.6" cy="45" r="2.4" fill="#0F172A" />
            <circle cx="66.5" cy="44" r="0.9" fill="#FFFFFF" />

            <ellipse cx="85" cy="45" rx="4.4" ry={isWake ? 5.2 : 4.6} fill="#FFFFFF" />
            <circle cx="85.6" cy="45" r="2.4" fill="#0F172A" />
            <circle cx="86.5" cy="44" r="0.9" fill="#FFFFFF" />
          </g>

          {/* Nose */}
          <path d="M75 46 Q77 51 74 53" fill="none" stroke="#0369A1" strokeWidth="1.6" strokeLinecap="round" />

          {/* Small Moustache & Beard */}
          <path d="M64 55 Q70 53 75 55 Q80 53 86 55" fill="none" stroke="#0F172A" strokeWidth="2.1" strokeLinecap="round" />
          <path d="M69 65 Q75 73 81 65 Q75 68 69 65 Z" fill="#0F172A" />

          {/* Mouth (speech-synced & expression-driven) */}
          {isSpeaking && mouthOpen ? (
            <ellipse cx="75" cy="59" rx="6" ry="4.2" fill="#7F1D1D" stroke="#0F172A" strokeWidth="1" />
          ) : isError ? (
            <path d="M68 61 Q75 56 82 61" fill="none" stroke="#0F172A" strokeWidth="2.1" strokeLinecap="round" />
          ) : isClarifying || isUnderstanding ? (
            <circle cx="75" cy="59" r="2.5" fill="#0F172A" />
          ) : (
            <path
              d={isSuccess || isWake ? "M66 57 Q75 66 84 57" : "M68 58 Q75 63 82 58"}
              fill="none"
              stroke="#0F172A"
              strokeWidth="2.1"
              strokeLinecap="round"
            />
          )}
        </g>
      </svg>
    </div>
  );
}
