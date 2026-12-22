import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { GrandRevealCloche } from "@/components/GrandRevealCloche";
import { GiftBoxReveal } from "@/components/GiftBoxReveal";
import { resolveDishImage, resolveRestaurantCover } from "@/lib/foodImages";
import manifest from "@/lib/imageManifest.json";

describe("5-tier image resolver and dietary safety", () => {
  it("assigns stable restaurant cover images and varies across restaurants", () => {
    const r1a = resolveRestaurantCover("R001", "Chaat Hub 1", "South Indian");
    const r1b = resolveRestaurantCover("R001", "Chaat Hub 1", "South Indian");
    expect(r1a.src).toBe(r1b.src);
    expect(r1a.tier).toBe("restaurant");

    const uniqueUsed = new Set(Object.values(manifest.restaurant_covers).filter(Boolean));
    expect(uniqueUsed.size).toBeGreaterThanOrEqual(8);
  });

  it("maps distinct dishes to accurate dish-specific photographs", () => {
    const palak = resolveDishImage("Palak Paneer", "veg");
    const aloo = resolveDishImage("Aloo Paratha", "veg");
    const pbm = resolveDishImage("Paneer Butter Masala", "veg");
    const chickenBiryani = resolveDishImage("Hyderabadi Chicken Biryani", "nonveg");
    const vegBiryani = resolveDishImage("Veg Dum Biryani", "veg");

    expect(palak.src).toBe("/images/food/palak-paneer.jpg");
    expect(aloo.src).toBe("/images/food/aloo-paratha.jpg");
    expect(pbm.src).toBe("/images/food/north-indian.jpg");
    expect(chickenBiryani.src).toBe("/images/food/chicken-biryani.jpg");
    expect(vegBiryani.src).toBe("/images/food/biryani.jpg");
    expect(new Set([palak.src, aloo.src, pbm.src]).size).toBe(3);
  });

  it("uses neutral placeholder for unmapped or diet-incompatible dishes", () => {
    const eggBiryani = resolveDishImage("Egg Biryani", "egg");
    expect(eggBiryani.isPlaceholder).toBe(true);
    expect(eggBiryani.src).toBeNull();

    // Even if someone passes veg_type="veg" for a non-veg dish name, never show chicken-biryani.jpg
    const mismatch = resolveDishImage("Chicken Biryani", "veg");
    expect(mismatch.src).not.toBe("/images/food/chicken-biryani.jpg");
    expect(mismatch.isPlaceholder).toBe(true);
  });
});

describe("Authentication reveal animations", () => {
  it("keeps cloche closed on idle/pending/error and reveals only on success", () => {
    const { rerender } = render(<GrandRevealCloche state="idle" />);
    expect(screen.getByTestId("grand-reveal-cloche").getAttribute("data-state")).toBe("idle");
    expect(screen.getByText(/Something delicious awaits\./i)).toBeTruthy();

    rerender(<GrandRevealCloche state="pending" />);
    expect(screen.getByText(/Preparing your experience\.\.\./i)).toBeTruthy();

    rerender(<GrandRevealCloche state="error" />);
    expect(screen.getByTestId("grand-reveal-cloche").getAttribute("data-state")).toBe("error");
    expect(screen.queryByText(/Your table is ready!/i)).toBeNull();

    rerender(<GrandRevealCloche state="revealed" />);
    expect(screen.getByText(/Your table is ready!/i)).toBeTruthy();
  });

  it("reveals gift box message only on confirmed registration", () => {
    const { rerender } = render(<GiftBoxReveal state="idle" />);
    expect(screen.queryByText(/Your delicious journey begins\./i)).toBeNull();

    rerender(<GiftBoxReveal state="revealed" />);
    expect(screen.getByText(/Your delicious journey begins\./i)).toBeTruthy();
  });
});
