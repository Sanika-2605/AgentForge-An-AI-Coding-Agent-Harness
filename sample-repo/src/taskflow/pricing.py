"""Invoice pricing calculation utilities (contains deliberate bugs for benchmarking)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable


@dataclass(frozen=True)
class LineItem:
    """Represents a single purchasable line item."""

    sku: str
    unit_price: Decimal | float | str
    quantity: int


def _to_decimal(value: Decimal | float | str) -> Decimal:
    return Decimal(str(value))


def calculate_subtotal(items: Iterable[LineItem]) -> Decimal:
    """Compute subtotal across line items.

    Expected behavior:
    - Reject negative unit_price or negative quantity with ValueError.
    - Return Decimal quantized to 2 decimal places using ROUND_HALF_UP.
    """
    total = Decimal("0")
    for item in items:
        total += _to_decimal(item.unit_price) * item.quantity
    return total.quantize(Decimal("0.01"))


def apply_bulk_discount(subtotal: Decimal, total_quantity: int) -> Decimal:
    """Apply tiered bulk discounts based on total item quantity.

    Expected tiers:
    - >= 50 items: 15% discount
    - >= 20 items: 10% discount
    - >= 10 items: 5% discount
    - < 10 items: 0% discount
    """
    amount = _to_decimal(subtotal)
    # BUG: off-by-one boundaries (uses > instead of >=)
    if total_quantity > 50:
        return amount * Decimal("0.85")
    if total_quantity > 20:
        return amount * Decimal("0.90")
    if total_quantity > 10:
        return amount * Decimal("0.95")
    return amount


def apply_percentage_discounts(amount: Decimal, discounts: Iterable[Decimal | float | str]) -> Decimal:
    """Apply multiple percentage discounts multiplicatively (compounded).

    Expected behavior:
    - Each discount rate must be in [0, 1] (raise ValueError otherwise).
    - Discounts stack multiplicatively: amount * (1 - d1) * (1 - d2) * ...
    """
    current = _to_decimal(amount)
    # BUG: stacks additively instead of multiplicatively and skips validation
    combined = sum((_to_decimal(d) for d in discounts), Decimal("0"))
    return current * (Decimal("1") - combined)


def calculate_invoice_total(
    items: Iterable[LineItem],
    percentage_discounts: Iterable[Decimal | float | str] = (),
    fixed_coupon: Decimal | float | str = Decimal("0"),
    tax_rate: Decimal | float | str = Decimal("0"),
) -> Decimal:
    """Compute final invoice total.

    Expected behavior:
    1. Compute subtotal and total quantity (validate non-negative prices/quantities).
    2. Validate fixed_coupon >= 0 and tax_rate in [0, 1].
    3. Apply bulk discount based on total quantity.
    4. Apply percentage discounts multiplicatively.
    5. Subtract fixed_coupon and clamp minimum taxable amount to 0.00.
    6. Apply tax on the discounted, post-coupon amount.
    7. Return Decimal quantized to 0.01 using ROUND_HALF_UP.
    """
    item_list = list(items)
    subtotal = calculate_subtotal(item_list)
    total_qty = sum(item.quantity for item in item_list)

    # BUG: applies tax BEFORE discounts and does not clamp coupon below zero
    taxed = subtotal * (Decimal("1") + _to_decimal(tax_rate))
    after_bulk = apply_bulk_discount(taxed, total_qty)
    after_pct = apply_percentage_discounts(after_bulk, percentage_discounts)
    final_amount = after_pct - _to_decimal(fixed_coupon)
    return final_amount.quantize(Decimal("0.01"))
