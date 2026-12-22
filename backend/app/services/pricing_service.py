"""Authoritative integer-paise pricing service shared by cart, preview, and order placement."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings, get_settings


@dataclass(frozen=True, slots=True)
class PricedLineItem:
    dish_id: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int


@dataclass(frozen=True, slots=True)
class PricingBreakdown:
    items: list[PricedLineItem]
    subtotal_paise: int
    delivery_fee_paise: int
    tax_paise: int
    discount_paise: int
    total_paise: int


def calculate_pricing(
    lines: list[tuple[str, int, int]],
    *,
    settings: Settings | None = None,
) -> PricingBreakdown:
    """Compute authoritative line totals, subtotal, fees, tax, discount, and total in integer paise.

    Simulation assumptions (ADR-009): default delivery fee = 0 paise, default tax = 0 paise,
    discount = 0 paise. These are simulation defaults, not real-world tax/GST calculations.
    """
    cfg = settings or get_settings()
    priced_items: list[PricedLineItem] = []
    subtotal_paise = 0

    for dish_id, quantity, unit_price_paise in lines:
        if quantity < 1 or unit_price_paise <= 0:
            raise ValueError(
                f"Invalid pricing line for {dish_id}: quantity={quantity}, unit_price_paise={unit_price_paise}."
            )
        line_total = quantity * unit_price_paise
        priced_items.append(
            PricedLineItem(
                dish_id=dish_id,
                quantity=quantity,
                unit_price_paise=unit_price_paise,
                line_total_paise=line_total,
            )
        )
        subtotal_paise += line_total

    delivery_fee_paise = cfg.default_delivery_fee_paise if priced_items else 0
    tax_paise = cfg.default_tax_paise if priced_items else 0
    discount_paise = 0
    total_paise = subtotal_paise + delivery_fee_paise + tax_paise - discount_paise

    return PricingBreakdown(
        items=priced_items,
        subtotal_paise=subtotal_paise,
        delivery_fee_paise=delivery_fee_paise,
        tax_paise=tax_paise,
        discount_paise=discount_paise,
        total_paise=total_paise,
    )
