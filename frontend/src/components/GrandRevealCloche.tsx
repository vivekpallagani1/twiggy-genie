"use client";

import React from "react";
import { FoodImage } from "@/components/FoodImage";

export type ClocheState = "idle" | "pending" | "revealed" | "error";

interface GrandRevealClocheProps {
  state: ClocheState;
}

/**
 * Signature Login Animation — The Grand Reveal.
 * Golden restaurant serving cloche with metallic SVG gradients, soft shadows,
 * light-sweep during pending auth, and smooth dome lift revealing an Indian meal on success.
 */
export function GrandRevealCloche({ state }: GrandRevealClocheProps) {
  const isPending = state === "pending";
  const isRevealed = state === "revealed";

  return (
    <div
      className="relative flex flex-col items-center justify-center py-6 px-4 rounded-3xl bg-gradient-to-br from-brand-cream via-white to-brand-orange-soft border border-brand-border shadow-card overflow-hidden"
      data-testid="grand-reveal-cloche"
      data-state={state}
    >
      {/* Ambient Golden Glow on Reveal */}
      <div
        aria-hidden="true"
        className={`absolute inset-0 pointer-events-none transition-opacity duration-500 ${
          isRevealed ? "opacity-100" : "opacity-0"
        }`}
        style={{
          background:
            "radial-gradient(circle at 50% 55%, rgba(255, 179, 71, 0.35), transparent 65%)",
        }}
      />

      <div className="relative w-64 h-52 flex items-end justify-center">
        {/* Rising Steam (visible only when revealed) */}
        {isRevealed && (
          <div
            aria-hidden="true"
            className="absolute bottom-24 flex gap-4 pointer-events-none z-20"
          >
            <span className="w-2 h-8 rounded-full bg-white/70 blur-[2px] animate-float-slow" />
            <span
              className="w-2.5 h-10 rounded-full bg-amber-100/80 blur-[2px] animate-float-slow"
              style={{ animationDelay: "0.4s" }}
            />
            <span
              className="w-2 h-7 rounded-full bg-white/70 blur-[2px] animate-float-slow"
              style={{ animationDelay: "0.8s" }}
            />
          </div>
        )}

        {/* Revealed Meal Underneath */}
        <div
          className={`absolute bottom-7 w-36 h-36 rounded-full p-1.5 bg-white shadow-card border-2 border-amber-300 transition-all duration-500 z-10 ${
            isRevealed ? "opacity-100 scale-100" : "opacity-0 scale-90"
          }`}
        >
          <FoodImage
            src="/images/food/north-indian.jpg"
            alt="Prepared Indian meal revealed under the golden serving dome"
            priority
            className="w-full h-full rounded-full"
          />
        </div>

        {/* Premium Ceramic Plate Base */}
        <div
          aria-hidden="true"
          className="relative z-10 w-56 h-7 rounded-full bg-gradient-to-b from-white to-orange-100 border border-amber-200 shadow-lg"
        />

        {/* Golden Serving Dome (Cloche) */}
        <svg
          viewBox="0 0 240 150"
          aria-hidden="true"
          className={`absolute bottom-6 w-56 h-36 z-20 transition-all duration-700 ease-out drop-shadow-xl ${
            isRevealed
              ? "-translate-y-24 -rotate-6 opacity-0 pointer-events-none"
              : isPending
                ? "-translate-y-1.5 scale-[1.01]"
                : "translate-y-0"
          }`}
        >
          <defs>
            <linearGradient id="goldDome" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#FFF3C4" />
              <stop offset="32%" stopColor="#FFB347" />
              <stop offset="68%" stopColor="#E07A18" />
              <stop offset="100%" stopColor="#9A3412" />
            </linearGradient>
            <linearGradient id="goldRim" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#B45309" />
              <stop offset="50%" stopColor="#FDE68A" />
              <stop offset="100%" stopColor="#9A3412" />
            </linearGradient>
          </defs>
          {/* Top Knob */}
          <circle cx="120" cy="22" r="10" fill="url(#goldDome)" stroke="#9A3412" strokeWidth="1.5" />
          <ellipse cx="117" cy="19" rx="3.5" ry="2.5" fill="#FFFBEB" opacity="0.85" />
          {/* Dome Body */}
          <path
            d="M 24 126 C 24 62, 66 30, 120 30 C 174 30, 216 62, 216 126 Z"
            fill="url(#goldDome)"
          />
          {/* Specular Reflection Highlight */}
          <path
            d="M 56 108 C 60 66, 86 44, 114 40"
            fill="none"
            stroke="#FFFBEB"
            strokeWidth="6"
            strokeLinecap="round"
            opacity={isPending ? "0.95" : "0.65"}
          />
          {/* Bottom Rim */}
          <rect x="16" y="122" width="208" height="10" rx="5" fill="url(#goldRim)" />
        </svg>
      </div>

      {/* Status Caption */}
      <div className="mt-3 text-center space-y-1 min-h-[44px]">
        {isRevealed ? (
          <p className="text-base font-bold text-emerald-800 animate-pop-in">
            Your table is ready!
          </p>
        ) : isPending ? (
          <p className="text-base font-semibold text-brand-orange-dark animate-pulse">
            Preparing your experience...
          </p>
        ) : state === "error" ? (
          <p className="text-sm font-medium text-red-800">
            Please check your credentials and try again.
          </p>
        ) : (
          <p className="text-sm font-medium text-brand-muted">Something delicious awaits.</p>
        )}
      </div>
    </div>
  );
}
