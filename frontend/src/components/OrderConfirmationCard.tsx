"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, MapPin, ShieldCheck, XCircle } from "lucide-react";
import { AlertBanner, Badge, Button, Card } from "@/components/ui";
import { formatRupeesFromPaise } from "@/lib/format";
import type { OrderPreviewResponse } from "@/lib/types";

interface OrderConfirmationCardProps {
  preview: OrderPreviewResponse;
  awaitingHighValueSecondStep: boolean;
  submitting: boolean;
  staleReason?: string | null;
  error?: string | null;
  onApproveFirst: (confirmationId: string, idempotencyKey: string) => Promise<void>;
  onApproveHighValue: (confirmationId: string, idempotencyKey: string) => Promise<void>;
  onDecline: () => void;
  onRequestNewPreview?: () => Promise<void>;
}

function makeIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function OrderConfirmationCard({
  preview,
  awaitingHighValueSecondStep,
  submitting,
  staleReason = null,
  error = null,
  onApproveFirst,
  onApproveHighValue,
  onDecline,
  onRequestNewPreview,
}: OrderConfirmationCardProps) {
  const [firstClickKey, setFirstClickKey] = useState(() => makeIdempotencyKey());
  const [secondClickKey, setSecondClickKey] = useState(() => makeIdempotencyKey());
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    setFirstClickKey(makeIdempotencyKey());
    setSecondClickKey(makeIdempotencyKey());
  }, [preview.confirmation_id]);

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 5000);
    return () => clearInterval(timer);
  }, []);

  const isExpired = new Date(preview.expires_at).getTime() <= nowMs;
  const blocked = Boolean(staleReason) || isExpired;
  const addressLine = String(preview.address_snapshot?.address_line ?? "Saved default address");
  const addressCity = String(preview.address_snapshot?.city ?? "");

  return (
    <Card className="p-6 border-2 border-brand-orange/80 bg-white space-y-4 animate-pop-in">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Badge tone="orange">Explicit Order Confirmation Required</Badge>
          <h3 className="text-xl font-bold text-brand-ink mt-2">{preview.restaurant_name}</h3>
          <p className="text-xs text-brand-muted font-mono mt-0.5">
            Confirmation ID: {preview.confirmation_id.slice(0, 12)}…
          </p>
        </div>
        <div className="text-right">
          <p className="text-2xl font-extrabold text-brand-orange-dark">
            {formatRupeesFromPaise(preview.total_paise)}
          </p>
          <p className="text-sm text-brand-muted inline-flex items-center gap-1">
            <Clock className="w-4 h-4 text-brand-orange-dark" aria-hidden="true" />
            ~{preview.eta_minutes} min {preview.is_eta_simulated ? "(simulated)" : ""}
          </p>
        </div>
      </div>

      {blocked && (
        <AlertBanner
          tone="warning"
          title="Preview no longer valid"
          message={
            staleReason ||
            "This order preview has expired. Request a fresh preview before confirming."
          }
          action={
            onRequestNewPreview && (
              <Button size="sm" onClick={onRequestNewPreview} disabled={submitting}>
                Refresh Preview
              </Button>
            )
          }
        />
      )}

      {error && <AlertBanner tone="error" message={error} />}

      <ul className="space-y-2 text-base border-y border-brand-border py-3.5">
        {preview.items.map((item) => (
          <li key={item.dish_id} className="flex justify-between gap-2">
            <span className="font-medium text-brand-ink">
              {item.quantity} × {item.dish_name}
            </span>
            <span className="font-semibold text-brand-ink">
              {formatRupeesFromPaise(item.line_total_paise)}
            </span>
          </li>
        ))}
      </ul>

      <div className="text-sm text-brand-muted space-y-1.5">
        <p className="flex items-start gap-2">
          <MapPin className="w-4 h-4 mt-0.5 shrink-0 text-brand-orange-dark" aria-hidden="true" />
          <span>
            Deliver to: {addressLine}
            {addressCity ? `, ${addressCity}` : ""}
          </span>
        </p>
        <p className="flex items-start gap-2 text-emerald-800">
          <ShieldCheck className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" />
          <span>
            Diet &amp; allergen checks verified against your profile. Expires at{" "}
            {new Date(preview.expires_at).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            })}
            .
          </span>
        </p>
      </div>

      {!blocked && preview.requires_high_value_confirm && !awaitingHighValueSecondStep && (
        <AlertBanner
          tone="warning"
          title="High-Value Order (> ₹2,000)"
          message={`This order totals ${formatRupeesFromPaise(preview.total_paise)}. Two separate explicit confirmations are required before placement.`}
        />
      )}

      {!blocked && awaitingHighValueSecondStep ? (
        <div className="p-4 rounded-2xl bg-amber-50 border-2 border-amber-400 space-y-3">
          <div className="flex items-start gap-2.5 text-amber-950">
            <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5 text-amber-700" aria-hidden="true" />
            <div className="text-sm sm:text-base">
              <p className="font-bold">Final High-Value Confirmation (Step 2 of 2)</p>
              <p>
                Please explicitly confirm placing this{" "}
                <strong>{formatRupeesFromPaise(preview.total_paise)}</strong> order from{" "}
                <strong>{preview.restaurant_name}</strong>.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2.5">
            <Button
              variant="primary"
              size="lg"
              disabled={submitting}
              onClick={() => onApproveHighValue(preview.confirmation_id, secondClickKey)}
            >
              <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
              {submitting ? "Placing Order..." : "Confirm High-Value Order (Step 2 of 2)"}
            </Button>
            <Button variant="outline" size="lg" disabled={submitting} onClick={onDecline}>
              <XCircle className="w-5 h-5" aria-hidden="true" />
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2.5">
          <Button
            size="lg"
            disabled={blocked || submitting}
            onClick={() => onApproveFirst(preview.confirmation_id, firstClickKey)}
          >
            <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
            {submitting
              ? "Processing..."
              : preview.requires_high_value_confirm
                ? "Approve Order (Step 1 of 2)"
                : "Confirm & Place Order"}
          </Button>
          <Button variant="outline" size="lg" disabled={submitting} onClick={onDecline}>
            <XCircle className="w-5 h-5" aria-hidden="true" />
            Decline / Modify Cart
          </Button>
        </div>
      )}
    </Card>
  );
}
