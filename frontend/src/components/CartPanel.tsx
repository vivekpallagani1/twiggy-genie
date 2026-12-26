"use client";

import React, { useState } from "react";
import { Clock, Minus, Plus, ShieldCheck, ShoppingBag, Trash2 } from "lucide-react";
import { FoodImage } from "@/components/FoodImage";
import { AlertBanner, Badge, Button, Card, DietBadge } from "@/components/ui";
import { getDishImage } from "@/lib/foodImages";
import { formatAllergen, formatRupeesFromPaise } from "@/lib/format";
import type { CartOut } from "@/lib/types";

interface CartPanelProps {
  cart: CartOut | null;
  loading?: boolean;
  mutating?: boolean;
  error?: string | null;
  onUpdateQuantity: (itemId: string, quantity: number) => Promise<void>;
  onRemoveItem: (itemId: string) => Promise<void>;
  onClearCart: () => Promise<void>;
  onPreviewOrder?: () => Promise<void>;
}

function formatConstraintLabel(key: string, value: unknown): string {
  if (key === "max_total_paise") {
    const rupees = Math.round(Number(value) / 100);
    return `Budget: ₹${Number.isFinite(rupees) ? rupees : String(value)}`;
  }
  if (key === "max_eta_minutes") return `Delivery ≤ ${value} min`;
  if (key === "min_spice_level") return `Spice ≥ ${value}/5`;
  if (key === "max_spice_level") return `Spice ≤ ${value}/5`;
  if (key === "requested_diet") return `Diet: ${String(value)}`;
  if (key === "additional_allergens") {
    const list = Array.isArray(value) ? value.join(", ") : String(value);
    return `Exclude: ${list}`;
  }
  return `${key.replace(/_/g, " ")}: ${String(value)}`;
}

export function CartPanel({
  cart,
  loading = false,
  mutating = false,
  error = null,
  onUpdateQuantity,
  onRemoveItem,
  onClearCart,
  onPreviewOrder,
}: CartPanelProps) {
  const [confirmClear, setConfirmClear] = useState(false);

  const hasItems = Boolean(cart && cart.items.length > 0);
  const constraintEntries = cart ? Object.entries(cart.constraints || {}) : [];

  return (
    <Card className="p-5 space-y-4">
      <div className="flex items-center justify-between gap-2 border-b border-brand-border pb-3">
        <div className="flex items-center gap-2.5">
          <span className="w-9 h-9 rounded-2xl bg-brand-orange-soft text-brand-orange-dark flex items-center justify-center">
            <ShoppingBag className="w-5 h-5" aria-hidden="true" />
          </span>
          <h2 className="font-bold text-lg text-brand-ink">Your Cart</h2>
        </div>
        {cart && hasItems && <Badge tone="neutral">v{cart.version}</Badge>}
      </div>

      {error && <AlertBanner tone="error" message={error} />}

      {loading && !cart ? (
        <p className="text-base text-brand-muted py-4">Loading your cart...</p>
      ) : !hasItems ? (
        <div className="py-8 text-center space-y-2">
          <p className="text-base font-medium text-brand-ink">Your cart is empty</p>
          <p className="text-sm text-brand-muted">
            Ask Genie for dishes or add items from a restaurant menu.
          </p>
        </div>
      ) : (
        cart && (
          <>
            <div className="flex items-center justify-between gap-2 rounded-2xl bg-brand-cream px-3.5 py-2.5 border border-brand-border">
              <div>
                <p className="font-bold text-sm text-brand-ink">{cart.restaurant_name}</p>
                {cart.eta_minutes != null && (
                  <p className="text-xs text-brand-muted inline-flex items-center gap-1 mt-0.5">
                    <Clock className="w-3.5 h-3.5 text-brand-orange-dark" aria-hidden="true" />
                    ~{cart.eta_minutes} min {cart.is_eta_simulated ? "(simulated)" : ""}
                  </p>
                )}
              </div>
              {cart.requires_high_value_confirm && (
                <Badge tone="amber">&gt; ₹2,000 Extra Confirm</Badge>
              )}
            </div>

            {constraintEntries.length > 0 && (
              <div className="p-3 rounded-2xl bg-orange-50/60 border border-orange-200 text-xs space-y-1.5">
                <p className="font-semibold text-brand-ink">Active Request Constraints</p>
                <div className="flex flex-wrap gap-1.5">
                  {constraintEntries.map(([k, v]) => (
                    <Badge key={k} tone="orange">
                      {formatConstraintLabel(k, v)}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            <ul className="space-y-3">
              {cart.items.map((item) => {
                const thumb = getDishImage(item.dish_name, undefined, item.veg_type);
                return (
                  <li
                    key={item.id}
                    className="rounded-2xl border border-brand-border bg-brand-cream/40 p-3 space-y-2.5 animate-pop-in"
                  >
                    <div className="flex items-start gap-3">
                      <FoodImage
                        src={thumb.src}
                        alt={thumb.alt}
                        className="w-12 h-12 rounded-xl shrink-0 border border-brand-border"
                      />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-start justify-between gap-2">
                          <p className="text-base font-semibold text-brand-ink leading-snug">
                            {item.dish_name}
                          </p>
                          <p className="text-base font-bold text-brand-orange-dark shrink-0">
                            {formatRupeesFromPaise(item.line_total_paise)}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-1 mt-1">
                          <DietBadge vegType={item.veg_type} jainFriendly={item.jain_friendly} />
                          {item.allergens.map((al) => (
                            <Badge key={al} tone="red">
                              {formatAllergen(al)}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs text-brand-muted">
                        {formatRupeesFromPaise(item.unit_price_paise)} each
                      </span>
                      <div className="flex items-center gap-1.5">
                        <div className="inline-flex items-center rounded-xl border border-brand-border bg-white">
                          <button
                            type="button"
                            aria-label={`Decrease quantity of ${item.dish_name}`}
                            disabled={mutating}
                            onClick={() =>
                              item.quantity <= 1
                                ? onRemoveItem(item.id)
                                : onUpdateQuantity(item.id, item.quantity - 1)
                            }
                            className="p-2 text-brand-ink disabled:opacity-40 active:scale-90 transition-transform"
                          >
                            <Minus className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          <span className="px-2.5 text-sm font-bold">{item.quantity}</span>
                          <button
                            type="button"
                            aria-label={`Increase quantity of ${item.dish_name}`}
                            disabled={mutating}
                            onClick={() => onUpdateQuantity(item.id, item.quantity + 1)}
                            className="p-2 text-brand-ink disabled:opacity-40 active:scale-90 transition-transform"
                          >
                            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        </div>
                        <button
                          type="button"
                          aria-label={`Remove ${item.dish_name}`}
                          disabled={mutating}
                          onClick={() => onRemoveItem(item.id)}
                          className="p-2 text-red-700 hover:bg-red-50 rounded-xl disabled:opacity-40"
                        >
                          <Trash2 className="w-4 h-4" aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>

            <div className="rounded-2xl bg-brand-cream p-3.5 border border-brand-border space-y-1.5 text-sm">
              <div className="flex justify-between text-brand-muted">
                <span>Subtotal</span>
                <span>{formatRupeesFromPaise(cart.subtotal_paise)}</span>
              </div>
              <div className="flex justify-between text-brand-muted">
                <span>Delivery Fee (sim)</span>
                <span>{formatRupeesFromPaise(cart.delivery_fee_paise)}</span>
              </div>
              <div className="flex justify-between text-brand-muted">
                <span>Tax (sim)</span>
                <span>{formatRupeesFromPaise(cart.tax_paise)}</span>
              </div>
              <div className="flex justify-between font-extrabold text-lg text-brand-ink pt-2 border-t border-brand-border">
                <span>Total</span>
                <span className="text-brand-orange-dark">
                  {formatRupeesFromPaise(cart.total_paise)}
                </span>
              </div>
            </div>

            <p className="text-xs text-emerald-800 flex items-start gap-1.5">
              <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{cart.safety_note}</span>
            </p>

            <div className="space-y-2 pt-1">
              {onPreviewOrder && (
                <Button
                  size="lg"
                  className="w-full"
                  disabled={mutating}
                  onClick={onPreviewOrder}
                >
                  Preview Order for Confirmation
                </Button>
              )}

              {!confirmClear ? (
                <Button
                  variant="outline"
                  size="sm"
                  className="w-full"
                  disabled={mutating}
                  onClick={() => setConfirmClear(true)}
                >
                  Clear Cart
                </Button>
              ) : (
                <div className="p-3 rounded-2xl bg-red-50 border border-red-200 space-y-2">
                  <p className="text-xs font-medium text-red-900">
                    Clear all items from your cart?
                  </p>
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="danger"
                      className="flex-1"
                      disabled={mutating}
                      onClick={async () => {
                        await onClearCart();
                        setConfirmClear(false);
                      }}
                    >
                      Yes, Clear
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="flex-1"
                      onClick={() => setConfirmClear(false)}
                    >
                      Keep
                    </Button>
                  </div>
                </div>
              )}
            </div>
          </>
        )
      )}
    </Card>
  );
}
