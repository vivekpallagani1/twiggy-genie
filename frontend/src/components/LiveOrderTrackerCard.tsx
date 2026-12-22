"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Bike,
  CheckCircle2,
  ChefHat,
  Clock,
  PackageCheck,
  Radio,
  Receipt,
  RefreshCw,
  Store,
  WifiOff,
  XCircle,
} from "lucide-react";
import { Badge, Button, Card } from "@/components/ui";
import { api } from "@/lib/api";
import { formatRupeesFromPaise } from "@/lib/format";
import type { OrderEventOut, OrderOut, ParsedSSEEvent } from "@/lib/types";

const LIFECYCLE_STEPS: Array<{
  key: OrderOut["status"];
  label: string;
  Icon: React.ComponentType<{ className?: string }>;
}> = [
  { key: "PLACED", label: "Order Placed", Icon: Receipt },
  { key: "ACCEPTED", label: "Accepted", Icon: Store },
  { key: "PREPARING", label: "Preparing", Icon: ChefHat },
  { key: "OUT_FOR_DELIVERY", label: "Out for Delivery", Icon: Bike },
  { key: "DELIVERED", label: "Delivered", Icon: PackageCheck },
];

const TERMINAL_STATUSES = new Set<string>(["DELIVERED", "CANCELLED"]);

type ConnectionState = "connecting" | "live" | "reconnecting" | "polling_fallback" | "completed";

interface LiveOrderTrackerCardProps {
  orderId: string;
  initialOrder?: OrderOut | null;
  compact?: boolean;
  onOrderUpdated?: (order: OrderOut) => void;
  onStatusAnnouncement?: (status: string, note: string | null) => void;
}

export function LiveOrderTrackerCard({
  orderId,
  initialOrder = null,
  compact = false,
  onOrderUpdated,
  onStatusAnnouncement,
}: LiveOrderTrackerCardProps) {
  const matchedInitial = initialOrder && initialOrder.id === orderId ? initialOrder : null;
  const [order, setOrder] = useState<OrderOut | null>(matchedInitial);
  const [connState, setConnState] = useState<ConnectionState>(
    matchedInitial && TERMINAL_STATUSES.has(matchedInitial.status) ? "completed" : "connecting",
  );
  const lastEventIdRef = useRef<string | null>(null);
  const seenStatusesRef = useRef<Set<string>>(
    new Set((matchedInitial?.events || []).map((e) => e.to_status)),
  );
  const latestStatusRef = useRef<string>(matchedInitial?.status || "");

  useEffect(() => {
    const nextInitial = initialOrder && initialOrder.id === orderId ? initialOrder : null;
    setOrder(nextInitial);
    lastEventIdRef.current = null;
    seenStatusesRef.current = new Set((nextInitial?.events || []).map((e) => e.to_status));
    latestStatusRef.current = nextInitial?.status || "";
    setConnState(
      nextInitial && TERMINAL_STATUSES.has(nextInitial.status) ? "completed" : "connecting",
    );

    let cancelled = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let fallbackTimer: ReturnType<typeof setInterval> | null = null;
    const controller = new AbortController();

    function applyStatusEvent(ev: ParsedSSEEvent) {
      if (ev.id && !ev.id.startsWith("snap-") && !ev.id.startsWith("term-")) {
        lastEventIdRef.current = ev.id;
      }

      if (ev.event === "order_snapshot" && ev.data.order) {
        const snap = ev.data.order as OrderOut;
        if (snap.id !== orderId) return;
        setOrder(snap);
        latestStatusRef.current = snap.status;
        for (const item of snap.events || []) {
          seenStatusesRef.current.add(item.to_status);
        }
        onOrderUpdated?.(snap);
        if (TERMINAL_STATUSES.has(snap.status)) {
          setConnState("completed");
        } else {
          setConnState("live");
        }
        return;
      }

      if (ev.event === "order_status_changed") {
        if (ev.data.order_id && String(ev.data.order_id) !== orderId) return;
        const toStatus = String(ev.data.to_status ?? "") as OrderOut["status"];
        const createdAt = String(ev.data.created_at ?? new Date().toISOString());
        const note = ev.data.note ? String(ev.data.note) : null;
        if (!toStatus || seenStatusesRef.current.has(toStatus)) {
          return;
        }
        seenStatusesRef.current.add(toStatus);
        latestStatusRef.current = toStatus;

        setOrder((prev) => {
          if (!prev || prev.id !== orderId) return prev;
          const nextEvent: OrderEventOut = {
            from_status: ev.data.from_status ? String(ev.data.from_status) : null,
            to_status: toStatus,
            actor: String(ev.data.actor ?? "simulator"),
            note,
            created_at: createdAt,
          };
          const updated: OrderOut = {
            ...prev,
            status: toStatus,
            status_updated_at: createdAt,
            events: prev.events.some((e) => e.to_status === toStatus)
              ? prev.events
              : [...prev.events, nextEvent],
          };
          onOrderUpdated?.(updated);
          return updated;
        });

        onStatusAnnouncement?.(toStatus, note);
        if (TERMINAL_STATUSES.has(toStatus)) {
          setConnState("completed");
        }
        return;
      }

      if (ev.event === "order_delivered" || ev.event === "order_cancelled") {
        const st = String(
          ev.data.status ?? (ev.event === "order_delivered" ? "DELIVERED" : "CANCELLED"),
        );
        latestStatusRef.current = st;
        setConnState("completed");
      }
    }

    function startPollingFallback() {
      if (cancelled) return;
      setConnState("polling_fallback");
      fallbackTimer = setInterval(async () => {
        if (cancelled) return;
        try {
          const latest = await api.trackOrder(orderId);
          if (cancelled || latest.id !== orderId) return;
          setOrder(latest);
          latestStatusRef.current = latest.status;
          onOrderUpdated?.(latest);
          if (TERMINAL_STATUSES.has(latest.status)) {
            setConnState("completed");
            if (fallbackTimer) clearInterval(fallbackTimer);
          }
        } catch {
          // keep trying on fallback
        }
      }, 5000);
    }

    async function startStream(attempt = 0) {
      if (cancelled) return;
      setConnState(attempt === 0 ? "connecting" : "reconnecting");
      try {
        await api.streamOrderEvents(orderId, applyStatusEvent, {
          signal: controller.signal,
          lastEventId: lastEventIdRef.current,
        });
        if (cancelled) return;
        if (TERMINAL_STATUSES.has(latestStatusRef.current)) {
          setConnState("completed");
        } else if (attempt < 2) {
          setConnState("reconnecting");
          reconnectTimer = setTimeout(() => {
            if (!cancelled) void startStream(attempt + 1);
          }, 1500 * (attempt + 1));
        } else {
          startPollingFallback();
        }
      } catch (err) {
        if (cancelled || (err as Error).name === "AbortError") return;
        if (attempt < 2) {
          setConnState("reconnecting");
          reconnectTimer = setTimeout(() => {
            if (!cancelled) void startStream(attempt + 1);
          }, 1500 * (attempt + 1));
        } else {
          startPollingFallback();
        }
      }
    }

    if (!TERMINAL_STATUSES.has(latestStatusRef.current)) {
      void startStream(0);
    }

    return () => {
      cancelled = true;
      controller.abort();
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (fallbackTimer) clearInterval(fallbackTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderId]);

  if (!order) {
    return (
      <Card className="p-5 text-base text-brand-muted">
        Connecting to live order stream for {orderId}...
      </Card>
    );
  }

  const currentIdx = LIFECYCLE_STEPS.findIndex((s) => s.key === order.status);
  const progressPct =
    order.status === "CANCELLED"
      ? 0
      : Math.max(10, Math.round(((currentIdx + 1) / LIFECYCLE_STEPS.length) * 100));

  return (
    <Card className="overflow-hidden border border-brand-border bg-white animate-fade-up">
      {/* Illustrated Simulated Delivery Header */}
      <div className="bg-gradient-to-r from-brand-orange-soft via-brand-cream to-white px-5 py-4 border-b border-brand-border flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="font-extrabold text-xl sm:text-2xl text-brand-ink">
              {order.restaurant_name}
            </h2>
            <Badge tone={order.status === "CANCELLED" ? "red" : "green"}>
              {order.status.replace(/_/g, " ")}
            </Badge>
            {connState === "live" && (
              <Badge tone="green">
                <Radio className="w-3.5 h-3.5" aria-hidden="true" />
                Live SSE
              </Badge>
            )}
            {connState === "reconnecting" && (
              <Badge tone="amber">
                <RefreshCw className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                Reconnecting
              </Badge>
            )}
            {connState === "polling_fallback" && (
              <Badge tone="amber">
                <WifiOff className="w-3.5 h-3.5" aria-hidden="true" />
                Polling Fallback
              </Badge>
            )}
          </div>
          <p className="text-xs text-brand-muted font-mono mt-1">Order {order.id}</p>
        </div>

        <div className="text-right">
          <p className="text-xl font-extrabold text-brand-orange-dark">
            {formatRupeesFromPaise(order.total_paise)}
          </p>
          <p className="text-sm text-brand-muted inline-flex items-center gap-1.5">
            <Clock className="w-4 h-4 text-brand-orange-dark" aria-hidden="true" />
            ~{order.eta_minutes} min (simulated arrival)
          </p>
        </div>
      </div>

      <div className="p-5 space-y-4">
        {order.status === "CANCELLED" ? (
          <div className="flex items-center gap-3 rounded-2xl bg-red-50 border border-red-200 p-4 text-red-900">
            <XCircle className="w-6 h-6 shrink-0" aria-hidden="true" />
            <div>
              <p className="font-bold text-base">Order Cancelled</p>
              <p className="text-sm">
                {order.cancellation_reason || "This simulated order was cancelled."}
              </p>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {/* Connected Journey Progress Bar */}
            <div className="h-2.5 w-full rounded-full bg-brand-cream border border-brand-border overflow-hidden">
              <div
                className="h-full rounded-full bg-gradient-to-r from-brand-orange to-emerald-600 transition-all duration-500"
                style={{ width: `${progressPct}%` }}
              />
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
              {LIFECYCLE_STEPS.map(({ key, label, Icon }, idx) => {
                const reached = currentIdx >= idx;
                const isCurrent = currentIdx === idx && order.status !== "DELIVERED";
                return (
                  <div
                    key={key}
                    className={`p-3 rounded-2xl border text-xs sm:text-sm flex flex-col items-start gap-1.5 transition-colors ${
                      reached
                        ? "border-emerald-300 bg-emerald-50/80 text-emerald-950 font-semibold"
                        : "border-brand-border bg-brand-cream/40 text-brand-muted"
                    }`}
                  >
                    <div className="flex items-center justify-between w-full">
                      <span
                        className={`w-8 h-8 rounded-xl flex items-center justify-center ${
                          isCurrent
                            ? "bg-brand-orange text-white shadow-glow"
                            : reached
                              ? "bg-emerald-600 text-white"
                              : "bg-white border border-brand-border text-brand-muted"
                        }`}
                      >
                        <Icon className="w-4 h-4" aria-hidden="true" />
                      </span>
                      {reached && (
                        <CheckCircle2 className="w-4 h-4 text-emerald-700" aria-hidden="true" />
                      )}
                    </div>
                    <span>{label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {compact && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-brand-border">
            <span className="text-xs text-brand-muted">
              Simulated delivery journey — updates pushed automatically
            </span>
            <Link href={`/orders/${order.id}`}>
              <Button size="sm" variant="outline">
                Full Tracking
              </Button>
            </Link>
          </div>
        )}
      </div>
    </Card>
  );
}
