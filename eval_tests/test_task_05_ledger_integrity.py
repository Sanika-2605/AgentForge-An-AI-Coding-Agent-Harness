"""Objective evaluation tests for Task 05: atomic double-entry ledger."""

from decimal import Decimal
import pytest

from taskflow.ledger import (
    CurrencyMismatchError,
    InsufficientFundsError,
    Ledger,
    LedgerError,
)


def test_create_account_and_normalization():
    ledger = Ledger()
    acc = ledger.create_account("a1", "usd", "100.005", "20.00")
    assert acc.currency == "USD"
    assert acc.balance == Decimal("100.01")
    assert acc.overdraft_limit == Decimal("20.00")


def test_create_account_validation():
    ledger = Ledger()
    ledger.create_account("a1", "USD", "10.00")
    with pytest.raises(ValueError):
        ledger.create_account("a1", "USD", "10.00")  # duplicate
    with pytest.raises(ValueError):
        ledger.create_account("a2", "   ", "10.00")  # empty currency
    with pytest.raises(ValueError):
        ledger.create_account("a3", "USD", "10.00", overdraft_limit="-1.00")
    with pytest.raises(ValueError):
        ledger.create_account("a4", "USD", "-10.01", overdraft_limit="10.00")


def test_transfer_atomicity_on_unknown_target():
    ledger = Ledger()
    ledger.create_account("a1", "USD", "50.00")
    with pytest.raises(KeyError):
        ledger.transfer("a1", "missing", "25.00")
    assert ledger.get_account("a1").balance == Decimal("50.00")
    assert ledger.transactions == ()


def test_transfer_currency_mismatch_is_atomic():
    ledger = Ledger()
    ledger.create_account("a1", "USD", "50.00")
    ledger.create_account("a2", "EUR", "50.00")
    with pytest.raises(CurrencyMismatchError):
        ledger.transfer("a1", "a2", "10.00")
    assert ledger.get_account("a1").balance == Decimal("50.00")
    assert ledger.get_account("a2").balance == Decimal("50.00")


def test_transfer_overdraft_and_validation():
    ledger = Ledger()
    ledger.create_account("a1", "USD", "10.00", overdraft_limit="5.00")
    ledger.create_account("a2", "USD", "0.00")
    with pytest.raises(InsufficientFundsError):
        ledger.transfer("a1", "a2", "15.01")
    with pytest.raises(ValueError):
        ledger.transfer("a1", "a1", "1.00")
    with pytest.raises(ValueError):
        ledger.transfer("a1", "a2", "0.00")
    with pytest.raises(ValueError):
        ledger.transfer("a1", "a2", "-5.00")

    tx = ledger.transfer("a1", "a2", "15.00", memo="max overdraft")
    assert tx.tx_id == 1
    assert ledger.get_account("a1").balance == Decimal("-5.00")
    assert ledger.get_account("a2").balance == Decimal("15.00")
    assert ledger.total_balance("usd") == Decimal("10.00")


def test_rollback_last_restores_balances():
    ledger = Ledger()
    with pytest.raises(LedgerError):
        ledger.rollback_last()

    ledger.create_account("a1", "USD", "100.00")
    ledger.create_account("a2", "USD", "20.00")
    tx1 = ledger.transfer("a1", "a2", "30.00")
    tx2 = ledger.transfer("a1", "a2", "10.00")
    assert tx1.tx_id == 1 and tx2.tx_id == 2

    reverted = ledger.rollback_last()
    assert reverted == tx2
    assert ledger.get_account("a1").balance == Decimal("70.00")
    assert ledger.get_account("a2").balance == Decimal("50.00")
    assert ledger.transactions == (tx1,)
    assert ledger.total_balance("USD") == Decimal("120.00")
