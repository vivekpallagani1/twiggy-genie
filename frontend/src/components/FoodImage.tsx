"use client";

import React, { useState } from "react";
import { Utensils } from "lucide-react";
import { cn } from "@/components/ui";

interface FoodImageProps {
  src: string | null;
  alt: string;
  className?: string;
  priority?: boolean;
}

export function FoodImage({
  src,
  alt,
  className,
  priority = false,
}: FoodImageProps) {
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={cn(
          "flex items-center justify-center bg-gradient-to-br from-brand-orange-soft via-brand-cream to-amber-100/70 text-brand-orange-dark/70",
          className,
        )}
      >
        <div className="w-10 h-10 rounded-full bg-white/80 border border-brand-border flex items-center justify-center shadow-sm">
          <Utensils className="w-5 h-5" aria-hidden="true" />
        </div>
      </div>
    );
  }

  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={alt}
      loading={priority ? "eager" : "lazy"}
      decoding="async"
      onError={() => setFailed(true)}
      className={cn("object-cover bg-brand-orange-soft", className)}
    />
  );
}
