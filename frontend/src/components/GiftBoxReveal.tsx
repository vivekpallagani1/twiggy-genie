"use client";

import React from "react";
import { FoodImage } from "@/components/FoodImage";

export type GiftBoxState = "idle" | "pending" | "revealed" | "error";

/**
 * Registration Animation — Orange Food Gift Box with Golden Ribbon.
 */
export function GiftBoxReveal({ state }: { state: GiftBoxState }) {
  const isPending = state === "pending";
  const isRevealed = state === "revealed";

  return (
    <div
      className="relative flex flex-col items-center justify-center py-5 px-4 rounded-3xl bg-gradient-to-br from-brand-cream via-white to-brand-orange-soft border border-brand-border shadow-card overflow-hidden"
      data-testid="gift-box-reveal"
      data-state={state}
    >
      <div className="relative w-52 h-44 flex items-end justify-center">
        {/* Revealed Welcome Meal */}
        <div
          className={`absolute bottom-14 w-28 h-28 rounded-full p-1 bg-white shadow-card border-2 border-amber-300 transition-all duration-500 z-10 ${
            isRevealed ? "opacity-100 scale-100 -translate-y-2" : "opacity-0 scale-75"
          }`}
        >
          <FoodImage
            src="/images/food/desserts.jpg"
            alt="Welcoming Indian sweets revealed from gift box"
            priority
            className="w-full h-full rounded-full"
          />
        </div>

        {/* Gift Box Lid */}
        <div
          aria-hidden="true"
          className={`absolute bottom-20 w-36 h-8 rounded-xl bg-gradient-to-r from-brand-orange to-brand-orange-dark shadow-md z-20 transition-all duration-500 flex items-center justify-center ${
            isRevealed
              ? "-translate-y-12 -rotate-12 opacity-0"
              : isPending
                ? "-translate-y-1.5"
                : ""
          }`}
        >
          <div className="w-6 h-full bg-brand-gold" />
        </div>

        {/* Gift Box Base */}
        <div
          aria-hidden="true"
          className="relative z-10 w-32 h-20 rounded-b-2xl bg-gradient-to-b from-brand-orange to-brand-orange-dark shadow-lg flex items-center justify-center"
        >
          <div className="w-6 h-full bg-brand-gold/95" />
        </div>
      </div>

      <div className="mt-2 text-center min-h-[28px]">
        {isRevealed ? (
          <p className="text-base font-bold text-emerald-800 animate-pop-in">
            Your delicious journey begins.
          </p>
        ) : isPending ? (
          <p className="text-sm font-semibold text-brand-orange-dark">
            Setting up your table...
          </p>
        ) : (
          <p className="text-sm font-medium text-brand-muted">
            Personalized cravings &amp; dietary care.
          </p>
        )}
      </div>
    </div>
  );
}
