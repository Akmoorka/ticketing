"""Деньги без float: Decimal, валюта, округление ROUND_HALF_UP до 0,01."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")


class CurrencyMismatch(ValueError):
    """Попытка сложить или сравнить суммы в разных валютах."""


def quantize(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str = "KGS"

    def __post_init__(self) -> None:
        raw = self.amount
        if isinstance(raw, (float, bool)):
            raise TypeError("Money не принимает float и bool: передайте Decimal, int или строку.")
        try:
            value = raw if isinstance(raw, Decimal) else Decimal(str(raw))
            if not value.is_finite():
                raise ValueError("Сумма должна быть конечной.")
            object.__setattr__(self, "amount", quantize(value))
        except InvalidOperation as exc:
            raise ValueError(f"Не сумма: {raw!r}") from exc

    @classmethod
    def zero(cls, currency: str = "KGS") -> Money:
        return cls(Decimal("0"), currency)

    @property
    def is_zero(self) -> bool:
        return self.amount == 0

    def _same_currency(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise TypeError("Ожидалось Money.")
        if self.currency != other.currency:
            raise CurrencyMismatch(f"{self.currency} и {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same_currency(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._same_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        self._same_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        self._same_currency(other)
        return self.amount >= other.amount
