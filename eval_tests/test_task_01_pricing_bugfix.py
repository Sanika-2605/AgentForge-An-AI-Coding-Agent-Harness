"""Objective evaluation tests for Task 01: pricing bug fixes."""

from decimal import Decimal
import pytest

from taskflow.pricing import (
    LineItem,
    apply_bulk_discount,
    apply_percentage_discounts,
    calculate_invoice_total,
    calculate_subtotal,
)


def test_subtotal_basic_and_rounding():
    items = [
        LineItem("A", "10.005", 1),
        LineItem("B", "2.50", 3),
    ]
    assert calculate_subtotal(items) == Decimal("17.51")


def test_subtotal_rejects_negative_price():
    with pytest.raises(ValueError):
        calculate_subtotal([LineItem("A", "-1.00", 1)])


def test_subtotal_rejects_negative_quantity():
    with pytest.raises(ValueError):
        calculate_subtotal([LineItem("A", "5.00", -2)])


@pytest.mark.parametrize(
    "qty,expected",
    [
        (0, Decimal("100.00")),
        (9, Decimal("100.00")),
        (10, Decimal("95.00")),
        (19, Decimal("95.00")),
        (20, Decimal("90.00")),
        (49, Decimal("90.00")),
        (50, Decimal("85.00")),
        (100, Decimal("85.00")),
    ],
)
def test_bulk_discount_exact_boundaries(qty, expected):
    assert apply_bulk_discount(Decimal("100.00"), qty).quantize(Decimal("0.01")) == expected


def test_percentage_discounts_multiplicative():
    # 100 * 0.9 * 0.8 = 72.00 (NOT 70.00 additive!)
    result = apply_percentage_discounts(Decimal("100.00"), ["0.10", "0.20"])
    assert result.quantize(Decimal("0.01")) == Decimal("72.00")


@pytest.mark.parametrize("bad_rate", ["-0.01", "1.01", "1.5"])
def test_percentage_discounts_validation(bad_rate):
    with pytest.raises(ValueError):
        apply_percentage_discounts(Decimal("100.00"), [bad_rate])


def test_invoice_total_order_of_operations():
    # qty=10 => subtotal 100.00 -> bulk 5% => 95.00 -> pct 10% => 85.50
    # -> coupon 5.50 => 80.00 -> tax 10% => 88.00
    items = [LineItem("SKU1", "10.00", 10)]
    total = calculate_invoice_total(
        items,
        percentage_discounts=["0.10"],
        fixed_coupon="5.50",
        tax_rate="0.10",
    )
    assert total == Decimal("88.00")


def test_invoice_total_clamps_coupon_to_zero():
    items = [LineItem("SKU1", "10.00", 1)]
    total = calculate_invoice_total(items, fixed_coupon="50.00", tax_rate="0.20")
    assert total == Decimal("0.00")


def test_invoice_total_rejects_invalid_coupon_and_tax():
    items = [LineItem("SKU1", "10.00", 1)]
    with pytest.raises(ValueError):
        calculate_invoice_total(items, fixed_coupon="-1.00")
    with pytest.raises(ValueError):
        calculate_invoice_total(items, tax_rate="1.25")
    with pytest.raises(ValueError):
        calculate_invoice_total(items, tax_rate="-0.05")
