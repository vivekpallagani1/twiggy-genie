import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { OrderConfirmationCard } from "@/components/OrderConfirmationCard";
import type { OrderPreviewResponse } from "@/lib/types";

function makePreview(overrides: Partial<OrderPreviewResponse> = {}): OrderPreviewResponse {
  return {
    confirmation_id: "conf-1234567890ab",
    expires_at: new Date(Date.now() + 10 * 60_000).toISOString(),
    restaurant_id: "R001",
    restaurant_name: "Dosa Plaza",
    items: [
      {
        dish_id: "D0001",
        dish_name: "Masala Dosa",
        quantity: 2,
        unit_price_paise: 15000,
        unit_price_rupees: 150,
        line_total_paise: 30000,
        line_total_rupees: 300,
      },
    ],
    subtotal_paise: 30000,
    delivery_fee_paise: 0,
    tax_paise: 0,
    discount_paise: 0,
    total_paise: 30000,
    total_rupees: 300,
    address_snapshot: { address_line: "12 MG Road", city: "Bengaluru" },
    eta_minutes: 25,
    prep_minutes: 15,
    travel_minutes: 10,
    distance_km: 2.5,
    is_eta_simulated: true,
    requires_high_value_confirm: false,
    first_approval_status: "PENDING",
    second_approval_status: "NOT_REQUIRED",
    dietary_and_allergen_check: { status: "PASSED" },
    ...overrides,
  };
}

describe("OrderConfirmationCard", () => {
  it("requires explicit click for normal orders and sends expected confirmation_id", () => {
    const onApproveFirst = vi.fn().mockResolvedValue(undefined);
    const onApproveHighValue = vi.fn().mockResolvedValue(undefined);
    const onDecline = vi.fn();

    render(
      <OrderConfirmationCard
        preview={makePreview()}
        awaitingHighValueSecondStep={false}
        submitting={false}
        onApproveFirst={onApproveFirst}
        onApproveHighValue={onApproveHighValue}
        onDecline={onDecline}
      />,
    );

    expect(onApproveFirst).not.toHaveBeenCalled();
    const btn = screen.getByRole("button", { name: /Confirm & Place Order/i });
    fireEvent.click(btn);
    expect(onApproveFirst).toHaveBeenCalledTimes(1);
    expect(onApproveFirst.mock.calls[0][0]).toBe("conf-1234567890ab");
  });

  it("renders separate Step 1 and Step 2 buttons for >₹2,000 orders", () => {
    const onApproveFirst = vi.fn().mockResolvedValue(undefined);
    const onApproveHighValue = vi.fn().mockResolvedValue(undefined);

    const { rerender } = render(
      <OrderConfirmationCard
        preview={makePreview({
          total_paise: 250000,
          total_rupees: 2500,
          requires_high_value_confirm: true,
        })}
        awaitingHighValueSecondStep={false}
        submitting={false}
        onApproveFirst={onApproveFirst}
        onApproveHighValue={onApproveHighValue}
        onDecline={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Approve Order \(Step 1 of 2\)/i }));
    expect(onApproveFirst).toHaveBeenCalledTimes(1);
    expect(onApproveHighValue).not.toHaveBeenCalled();

    rerender(
      <OrderConfirmationCard
        preview={makePreview({
          total_paise: 250000,
          total_rupees: 2500,
          requires_high_value_confirm: true,
        })}
        awaitingHighValueSecondStep={true}
        submitting={false}
        onApproveFirst={onApproveFirst}
        onApproveHighValue={onApproveHighValue}
        onDecline={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Confirm High-Value Order \(Step 2 of 2\)/i }));
    expect(onApproveHighValue).toHaveBeenCalledTimes(1);
    expect(onApproveHighValue.mock.calls[0][0]).toBe("conf-1234567890ab");
  });

  it("disables approval when preview is stale", () => {
    render(
      <OrderConfirmationCard
        preview={makePreview()}
        awaitingHighValueSecondStep={false}
        submitting={false}
        staleReason="Cart changed"
        onApproveFirst={vi.fn()}
        onApproveHighValue={vi.fn()}
        onDecline={vi.fn()}
      />,
    );

    const btn = screen.getByRole("button", { name: /Confirm & Place Order/i });
    expect((btn as HTMLButtonElement).disabled).toBe(true);
  });
});
