"""Double-entry financial ledger (contains deliberate bugs for benchmarking)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


class LedgerError(Exception):
    """Base error for ledger operations."""


class CurrencyMismatchError(LedgerError):
    """Raised when transferring between accounts with different currencies."""


class InsufficientFundsError(LedgerError):
    """Raised when an account lacks funds (considering overdraft limit)."""


@dataclass
class Account:
    """Represents a ledger account."""

    account_id: str
    currency: str
    balance: Decimal
    overdraft_limit: Decimal = Decimal("0.00")


@dataclass(frozen=True)
class Transaction:
    """Immutable record of a completed transfer."""

    tx_id: int
    source_id: str
    target_id: str
    amount: Decimal
    currency: str
    memo: str = ""


class Ledger:
    """Simple atomic double-entry ledger.

    Expected invariants:
    - All monetary amounts are stored as Decimal quantized to 0.01 (ROUND_HALF_UP).
    - create_account: rejects duplicate account_id, empty currency, negative overdraft_limit,
      or initial_balance < -overdraft_limit with ValueError. Normalize currency to uppercase.
    - transfer: strictly atomic! If any validation fails, NO account balances or history change.
      - Reject unknown accounts with KeyError.
      - Reject self-transfers (source_id == target_id) with ValueError.
      - Reject amount <= 0 with ValueError.
      - Reject mismatched currencies with CurrencyMismatchError.
      - Enforce source.balance - amount >= -source.overdraft_limit else InsufficientFundsError.
      - Record Transaction with incrementing tx_id starting at 1.
    - rollback_last: revert the most recent successful transfer atomically and return it.
      Raise LedgerError if no transactions exist.
    - total_balance(currency): sum balances of all accounts in the given currency (case-insensitive),
      quantized to 0.01. Must remain invariant across transfers and rollbacks.
    """

    def __init__(self) -> None:
        self._accounts: dict[str, Account] = {}
        self._transactions: list[Transaction] = []
        self._next_id = 1

    def create_account(
        self,
        account_id: str,
        currency: str,
        initial_balance: Decimal | float | str = Decimal("0.00"),
        overdraft_limit: Decimal | float | str = Decimal("0.00"),
    ) -> Account:
        bal = Decimal(str(initial_balance))
        limit = Decimal(str(overdraft_limit))
        account = Account(account_id=account_id, currency=currency, balance=bal, overdraft_limit=limit)
        self._accounts[account_id] = account
        return account

    def get_account(self, account_id: str) -> Account:
        return self._accounts[account_id]

    def transfer(
        self,
        source_id: str,
        target_id: str,
        amount: Decimal | float | str,
        memo: str = "",
    ) -> Transaction:
        amt = Decimal(str(amount))
        # BUG: non-atomic, skips currency/self/amount/overdraft checks
        source = self._accounts[source_id]
        source.balance -= amt
        target = self._accounts[target_id]
        target.balance += amt
        tx = Transaction(
            tx_id=self._next_id,
            source_id=source_id,
            target_id=target_id,
            amount=amt,
            currency=source.currency,
            memo=memo,
        )
        self._next_id += 1
        self._transactions.append(tx)
        return tx

    def rollback_last(self) -> Transaction:
        # BUG: not implemented
        raise NotImplementedError("rollback_last is not yet implemented")

    def total_balance(self, currency: str) -> Decimal:
        target = currency.upper()
        total = sum(
            (acc.balance for acc in self._accounts.values() if acc.currency == target),
            Decimal("0.00"),
        )
        return total.quantize(Decimal("0.01"))

    @property
    def transactions(self) -> tuple[Transaction, ...]:
        return tuple(self._transactions)
