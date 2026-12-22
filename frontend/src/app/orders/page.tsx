"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Clock, Package, Receipt } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { AlertBanner, Badge, Button, Card, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { formatRupeesFromPaise } from "@/lib/format";
import type { OrderOut } from "@/lib/types";

function statusTone(status: OrderOut["status"]): "green" | "orange" | "red" | "amber" | "neutral" {
  switch (status) {
    case "DELIVERED":
      return "green";
    case "CANCELLED":
      return "red";
    case "OUT_FOR_DELIVERY":
    case "PREPARING":
      return "orange";
    default:
      return "amber";
  }
}

export default function OrdersPage() {
  const { user, loading: authLoading } = useAuth();
  const router = useRouter();
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listOrders();
      setOrders(list);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not load orders.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login?next=/orders");
      return;
    }
    if (user) {
      void loadOrders();
    }
  }, [authLoading, user, router, loadOrders]);

  if (authLoading || loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-8">
        <Spinner label="Loading your order history..." />
      </div>
    );
  }

  return (
    <div className="max-w-5xl w-full mx-auto px-4 sm:px-6 py-8 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-brand-ink">Your Orders</h1>
            <p className="text-sm text-brand-muted">
              Simulated order history with persisted lifecycle status transitions.
            </p>
          </div>
          <Link href="/genie">
            <Button size="sm">New Order with Genie</Button>
          </Link>
        </div>

        {error && <AlertBanner tone="error" message={error} />}

        {orders.length === 0 ? (
          <Card className="p-8 text-center space-y-3">
            <Package className="w-10 h-10 text-brand-muted mx-auto" aria-hidden="true" />
            <p className="text-sm text-brand-muted">You have not placed any orders yet.</p>
            <Link href="/restaurants">
              <Button size="sm" variant="secondary">
                Browse Restaurants
              </Button>
            </Link>
          </Card>
        ) : (
          <div className="space-y-4">
            {orders.map((ord) => (
              <Card key={ord.id} className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex items-center gap-2 flex-wrap">
                    <h2 className="font-semibold text-base text-brand-ink">{ord.restaurant_name}</h2>
                    <Badge tone={statusTone(ord.status)}>{ord.status.replace(/_/g, " ")}</Badge>
                  </div>
                  <p className="text-xs text-brand-muted font-mono">Order ID: {ord.id}</p>
                  <p className="text-sm text-brand-ink">
                    {ord.items.map((i) => `${i.quantity} × ${i.dish_name}`).join(", ")}
                  </p>
                  <p className="text-xs text-brand-muted inline-flex items-center gap-3">
                    <span>Placed {new Date(ord.placed_at).toLocaleString()}</span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                      ~{ord.eta_minutes} min (sim)
                    </span>
                  </p>
                </div>

                <div className="flex sm:flex-col items-center sm:items-end justify-between gap-2 shrink-0">
                  <span className="text-lg font-bold text-brand-ink">
                    {formatRupeesFromPaise(ord.total_paise)}
                  </span>
                  <Link href={`/orders/${ord.id}`}>
                    <Button size="sm" variant="outline">
                      <Receipt className="w-4 h-4" aria-hidden="true" />
                      Track &amp; Details
                    </Button>
                  </Link>
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>
  );
}
