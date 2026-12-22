"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, MapPin, RefreshCw, XCircle } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { LiveOrderTrackerCard } from "@/components/LiveOrderTrackerCard";
import { AlertBanner, Button, Card, Input, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { formatRupeesFromPaise } from "@/lib/format";
import type { OrderOut } from "@/lib/types";

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const orderId = params.id;
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();

  const [order, setOrder] = useState<OrderOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [cancelling, setCancelling] = useState(false);

  const loadOrder = useCallback(async () => {
    try {
      const ord = await api.trackOrder(orderId);
      setOrder(ord);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not load order.");
    } finally {
      setLoading(false);
    }
  }, [orderId]);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace(`/login?next=/orders/${orderId}`);
      return;
    }
    if (!user) return;
    void loadOrder();
  }, [authLoading, user, router, orderId, loadOrder]);

  async function handleCancelOrder(e: React.FormEvent) {
    e.preventDefault();
    setCancelling(true);
    setError(null);
    try {
      const updated = await api.cancelOrder(orderId, cancelReason.trim() || undefined);
      setOrder(updated);
      setCancelOpen(false);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not cancel order.");
    } finally {
      setCancelling(false);
    }
  }

  if (authLoading || loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-8">
        <Spinner label="Loading order tracking..." />
      </div>
    );
  }

  const canCancel = order && (order.status === "PLACED" || order.status === "ACCEPTED");

  return (
    <div className="max-w-4xl w-full mx-auto px-4 sm:px-6 py-8 space-y-6">
        <div className="flex items-center justify-between gap-3">
          <Link
            href="/orders"
            className="inline-flex items-center gap-1.5 text-sm text-brand-muted hover:text-brand-ink"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            Back to orders
          </Link>
          <Button size="sm" variant="outline" onClick={() => void loadOrder()}>
            <RefreshCw className="w-4 h-4" aria-hidden="true" />
            Refresh Status
          </Button>
        </div>

        {error && <AlertBanner tone="error" message={error} />}

        {order && (
          <>
            <LiveOrderTrackerCard
              orderId={order.id}
              initialOrder={order}
              onOrderUpdated={(updated) => setOrder(updated)}
            />

            {order.status === "CANCELLED" && (
              <AlertBanner
                tone="error"
                title="Order Cancelled"
                message={order.cancellation_reason || "This order was cancelled."}
              />
            )}

            {canCancel && (
              <Card className="p-4 space-y-3">
                {!cancelOpen ? (
                  <Button variant="danger" size="sm" onClick={() => setCancelOpen(true)}>
                    <XCircle className="w-4 h-4" aria-hidden="true" />
                    Cancel Order
                  </Button>
                ) : (
                  <form
                    onSubmit={handleCancelOrder}
                    className="p-4 rounded-xl bg-red-50 border border-red-200 space-y-3"
                  >
                    <p className="text-sm font-semibold text-red-900">
                      Confirm Order Cancellation
                    </p>
                    <Input
                      value={cancelReason}
                      onChange={(e) => setCancelReason(e.target.value)}
                      placeholder="Optional reason for cancelling..."
                    />
                    <div className="flex gap-2">
                      <Button type="submit" variant="danger" size="sm" disabled={cancelling}>
                        {cancelling ? "Cancelling..." : "Yes, Cancel Order"}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setCancelOpen(false)}
                      >
                        Keep Order
                      </Button>
                    </div>
                  </form>
                )}
              </Card>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <Card className="p-5 space-y-3">
                <h2 className="font-semibold text-base text-brand-ink">Items &amp; Total</h2>
                <ul className="space-y-2 text-sm divide-y divide-brand-border">
                  {order.items.map((item) => (
                    <li key={item.dish_id} className="pt-2 first:pt-0 flex justify-between gap-2">
                      <span>
                        {item.quantity} × {item.dish_name}
                      </span>
                      <span className="font-medium">
                        {formatRupeesFromPaise(item.line_total_paise)}
                      </span>
                    </li>
                  ))}
                </ul>
                <div className="border-t border-brand-border pt-3 flex justify-between font-bold text-sm">
                  <span>Total Paid (Simulated)</span>
                  <span>{formatRupeesFromPaise(order.total_paise)}</span>
                </div>
                <p className="text-xs text-brand-muted flex items-start gap-1.5">
                  <MapPin className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                  <span>
                    {String(order.address_snapshot?.address_line ?? "Saved address")},{" "}
                    {String(order.address_snapshot?.city ?? "")}
                  </span>
                </p>
              </Card>

              <Card className="p-5 space-y-3">
                <h2 className="font-semibold text-base text-brand-ink">Persisted Status History</h2>
                <ul className="space-y-3 text-xs">
                  {order.events.map((ev, idx) => (
                    <li key={`${ev.to_status}-${idx}`} className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-semibold text-brand-ink">
                          {ev.to_status.replace(/_/g, " ")}
                        </p>
                        {ev.note && <p className="text-brand-muted">{ev.note}</p>}
                      </div>
                      <span className="text-brand-muted shrink-0">
                        {new Date(ev.created_at).toLocaleTimeString()}
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            </div>
          </>
        )}
      </div>
  );
}
