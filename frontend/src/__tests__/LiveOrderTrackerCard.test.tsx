import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { LiveOrderTrackerCard } from "@/components/LiveOrderTrackerCard";
import { api } from "@/lib/api";
import type { OrderOut, ParsedSSEEvent } from "@/lib/types";

function makeOrder(
  id = "ORD-TEST-001",
  status: OrderOut["status"] = "PLACED",
  restaurantName = "Dosa Plaza",
): OrderOut {
  return {
    id,
    user_id: "u1",
    restaurant_id: "R001",
    restaurant_name: restaurantName,
    confirmation_id: "cnf-1",
    status,
    subtotal_paise: 25000,
    delivery_fee_paise: 0,
    tax_paise: 0,
    total_paise: 25000,
    total_rupees: 250,
    eta_minutes: 25,
    prep_minutes: 15,
    travel_minutes: 10,
    distance_km: 2.0,
    is_eta_simulated: true,
    address_snapshot: { address_line: "MG Road", city: "Bengaluru" },
    cancellation_reason: null,
    placed_at: new Date().toISOString(),
    status_updated_at: new Date().toISOString(),
    items: [],
    events: [
      {
        from_status: null,
        to_status: status,
        actor: "user",
        note: "Order event",
        created_at: new Date().toISOString(),
      },
    ],
  };
}

describe("LiveOrderTrackerCard", () => {
  it("subscribes to SSE order events, deduplicates statuses, and completes on delivery", async () => {
    const spy = vi.spyOn(api, "streamOrderEvents").mockImplementation(
      async (_orderId, onEvent) => {
        const events: ParsedSSEEvent[] = [
          {
            id: "snap-1",
            event: "order_snapshot",
            data: { order: makeOrder("ORD-TEST-001", "PLACED") },
          },
          {
            id: "ev-2",
            event: "order_status_changed",
            data: {
              order_id: "ORD-TEST-001",
              from_status: "PLACED",
              to_status: "ACCEPTED",
              actor: "simulator",
              note: "Accepted",
              created_at: new Date().toISOString(),
            },
          },
          {
            id: "ev-2",
            event: "order_status_changed",
            data: {
              order_id: "ORD-TEST-001",
              from_status: "PLACED",
              to_status: "ACCEPTED",
              actor: "simulator",
              note: "Accepted",
              created_at: new Date().toISOString(),
            },
          },
          {
            id: "ev-5",
            event: "order_status_changed",
            data: {
              order_id: "ORD-TEST-001",
              from_status: "OUT_FOR_DELIVERY",
              to_status: "DELIVERED",
              actor: "simulator",
              note: "Delivered",
              created_at: new Date().toISOString(),
            },
          },
          {
            id: "term-1",
            event: "order_delivered",
            data: { order_id: "ORD-TEST-001", status: "DELIVERED" },
          },
        ];
        for (const ev of events) {
          onEvent(ev);
        }
      },
    );

    render(
      <LiveOrderTrackerCard
        orderId="ORD-TEST-001"
        initialOrder={makeOrder("ORD-TEST-001", "PLACED")}
        compact
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("DELIVERED")).toBeTruthy();
    });
    expect(spy).toHaveBeenCalledTimes(1);
    spy.mockRestore();
  });

  it("reconnects when stream resolves prematurely before terminal status", async () => {
    let calls = 0;
    const spy = vi.spyOn(api, "streamOrderEvents").mockImplementation(
      async (_orderId, onEvent) => {
        calls += 1;
        onEvent({
          id: "snap-1",
          event: "order_snapshot",
          data: { order: makeOrder("ORD-PREMATURE", "PLACED") },
        });
        // Prematurely resolves without DELIVERED/CANCELLED on first attempt
      },
    );

    render(
      <LiveOrderTrackerCard
        orderId="ORD-PREMATURE"
        initialOrder={makeOrder("ORD-PREMATURE", "PLACED")}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Reconnecting")).toBeTruthy();
    });
    expect(calls).toBe(1);
    spy.mockRestore();
  });

  it("resets tracking state and cursor when orderId changes", async () => {
    const spy = vi.spyOn(api, "streamOrderEvents").mockImplementation(
      async (orderId, onEvent) => {
        onEvent({
          id: `snap-${orderId}`,
          event: "order_snapshot",
          data: {
            order: makeOrder(
              orderId,
              "DELIVERED",
              orderId === "ORD-1" ? "First Rest" : "Second Rest",
            ),
          },
        });
      },
    );

    const { rerender } = render(
      <LiveOrderTrackerCard
        orderId="ORD-1"
        initialOrder={makeOrder("ORD-1", "PLACED", "First Rest")}
      />,
    );
    await waitFor(() => expect(screen.getByText("First Rest")).toBeTruthy());

    rerender(
      <LiveOrderTrackerCard
        orderId="ORD-2"
        initialOrder={makeOrder("ORD-2", "PLACED", "Second Rest")}
      />,
    );
    await waitFor(() => expect(screen.getByText("Second Rest")).toBeTruthy());
    expect(screen.queryByText("First Rest")).toBeNull();
    spy.mockRestore();
  });
});
