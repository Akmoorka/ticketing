"""Расчёт цены заказа: сумма билетов − скидка + сервисный сбор. Чистая функция, без БД."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from .allocation import allocate
from .money import CurrencyMismatch, Money, quantize

FEE_RATE = Decimal("0.05")
PERCENT = "percent"
FIXED = "fixed"


@dataclass(frozen=True)
class TicketLine:
    ticket_type_id: int
    price: Money


@dataclass(frozen=True)
class PromoRule:
    kind: str
    value: Decimal
    ticket_type_ids: frozenset[int] = frozenset()  # пусто = действует на все категории

    def __post_init__(self) -> None:
        if isinstance(self.value, (float, bool)):
            raise TypeError("Значение промокода: Decimal, int или строка, не float.")
        value = self.value if isinstance(self.value, Decimal) else Decimal(str(self.value))
        if self.kind == PERCENT:
            if not Decimal("1") <= value <= Decimal("100"):
                raise ValueError("Процент скидки: от 1 до 100.")
        elif self.kind == FIXED:
            if value <= 0:
                raise ValueError("Фиксированная скидка должна быть больше нуля.")
        else:
            raise ValueError(f"Неизвестный вид промокода: {self.kind!r}")
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "ticket_type_ids", frozenset(self.ticket_type_ids))


@dataclass(frozen=True)
class TicketPrice:
    ticket_type_id: int
    price: Money
    discount: Money
    fee: Money

    @property
    def payable(self) -> Money:
        return self.price - self.discount + self.fee


@dataclass(frozen=True)
class PricedOrder:
    subtotal: Money
    discount: Money
    fee: Money
    total: Money
    tickets: tuple[TicketPrice, ...]

    @property
    def is_free(self) -> bool:
        return self.total.is_zero


def price_order(
    lines: Sequence[TicketLine], *, promo: PromoRule | None = None, fee_rate: Decimal = FEE_RATE
) -> PricedOrder:
    if not lines:
        raise ValueError("В заказе нет билетов.")
    currency = lines[0].price.currency
    if any(line.price.currency != currency for line in lines):
        raise CurrencyMismatch("Все билеты заказа должны быть в одной валюте.")
    prices = [line.price.amount for line in lines]
    if any(price < 0 for price in prices):
        raise ValueError("Цена билета не может быть отрицательной.")
    subtotal = sum(prices, Decimal("0"))

    eligible = [
        promo is not None and (not promo.ticket_type_ids or line.ticket_type_id in promo.ticket_type_ids)
        for line in lines
    ]
    eligible_sum = sum((p for p, ok in zip(prices, eligible, strict=True) if ok), Decimal("0"))
    discount = Decimal("0.00")
    if promo is not None:
        wanted = quantize(eligible_sum * promo.value / 100) if promo.kind == PERCENT else quantize(promo.value)
        discount = min(wanted, eligible_sum)  # итог не уходит в минус, скидка только на подходящие билеты
    discount_shares = allocate(
        discount, [p if ok else Decimal("0") for p, ok in zip(prices, eligible, strict=True)]
    )

    net = subtotal - discount
    fee = quantize(net * fee_rate)
    fee_shares = allocate(fee, prices)

    tickets = tuple(
        TicketPrice(line.ticket_type_id, line.price, Money(d, currency), Money(f, currency))
        for line, d, f in zip(lines, discount_shares, fee_shares, strict=True)
    )
    return PricedOrder(
        subtotal=Money(subtotal, currency),
        discount=Money(discount, currency),
        fee=Money(fee, currency),
        total=Money(net + fee, currency),
        tickets=tickets,
    )
