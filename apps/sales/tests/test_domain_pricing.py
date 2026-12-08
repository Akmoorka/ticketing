import random
from decimal import Decimal

import pytest

from apps.sales.domain.money import CurrencyMismatch, Money
from apps.sales.domain.pricing import FIXED, PERCENT, PromoRule, TicketLine, price_order


def lines(prices, ids=None, currency="KGS"):
    ids = ids or [1] * len(prices)
    return [TicketLine(i, Money(p, currency)) for p, i in zip(prices, ids, strict=True)]


def percent(value, ids=()):
    return PromoRule(PERCENT, Decimal(value), frozenset(ids))


def fixed(value, ids=()):
    return PromoRule(FIXED, Decimal(value), frozenset(ids))


def assert_invariants(order):
    t = order.tickets
    assert sum(x.price.amount for x in t) == order.subtotal.amount
    assert sum(x.discount.amount for x in t) == order.discount.amount
    assert sum(x.fee.amount for x in t) == order.fee.amount
    assert order.total.amount >= 0
    assert order.total.amount == order.subtotal.amount - order.discount.amount + order.fee.amount
    assert sum(x.payable.amount for x in t) == order.total.amount
    for x in t:
        assert 0 <= x.discount.amount <= x.price.amount
        assert x.fee.amount >= 0


def test_example_from_the_assignment():
    order = price_order(lines(["2000", "2000", "1000", "1000"], [3, 3, 5, 5]), promo=percent(10))
    assert (order.subtotal.amount, order.discount.amount) == (Decimal("6000.00"), Decimal("600.00"))
    assert (order.fee.amount, order.total.amount) == (Decimal("270.00"), Decimal("5670.00"))
    assert order.tickets[0].discount.amount == Decimal("200.00")
    assert order.tickets[0].fee.amount == Decimal("90.00")
    assert_invariants(order)


@pytest.mark.parametrize(
    "price, fee",
    [("0.10", "0.01"), ("0.09", "0.00"), ("0.30", "0.02"), ("100.00", "5.00"), ("19.99", "1.00")],
)
def test_fee_is_five_percent_rounded_half_up(price, fee):
    order = price_order(lines([price]))
    assert order.fee.amount == Decimal(fee)
    assert order.total.amount == Decimal(price) + Decimal(fee)


def test_percent_discount_rounds_half_up():
    order = price_order(lines(["0.05"]), promo=percent("10"))
    assert order.discount.amount == Decimal("0.01")
    assert_invariants(order)


def test_hundred_percent_promo_makes_order_free():
    order = price_order(lines(["500", "700"]), promo=percent("100"))
    assert order.total.amount == 0 and order.fee.amount == 0 and order.is_free
    assert_invariants(order)


def test_free_event_is_free_without_promo():
    order = price_order(lines(["0", "0"]))
    assert order.is_free and order.fee.amount == 0
    assert_invariants(order)


def test_fixed_discount_larger_than_total_does_not_go_negative():
    order = price_order(lines(["100", "50"]), promo=fixed("9999"))
    assert order.discount.amount == Decimal("150.00") and order.total.amount == 0
    assert_invariants(order)


def test_promo_applies_only_to_listed_categories():
    order = price_order(lines(["300", "700"], [1, 2]), promo=fixed("500", ids=[1]))
    assert order.discount.amount == Decimal("300.00")
    assert order.tickets[0].discount.amount == Decimal("300.00")
    assert order.tickets[1].discount.amount == 0
    assert_invariants(order)


def test_promo_for_absent_category_gives_no_discount():
    order = price_order(lines(["300"], [1]), promo=percent("50", ids=[99]))
    assert order.discount.amount == 0
    assert_invariants(order)


AWKWARD = [
    (["100", "100", "100"], fixed("1")),
    (["0.01", "0.01"], fixed("0.01")),
    (["0.01"], percent("100")),
    (["1500", "1500", "999.99", "0.01", "3", "17.77", "2500"], percent("33")),
    (["10", "20", "30"], fixed("0.01")),
    (["0.03", "0.03", "0.03"], fixed("0.05")),
    (["100", "200"], None),
    (["33.33", "33.33", "33.34"], percent("7")),
    (["5", "0", "5"], percent("50")),
    (["1"] * 9, fixed("2")),
]


@pytest.mark.parametrize("prices, promo", AWKWARD)
def test_awkward_cases_keep_all_invariants(prices, promo):
    assert_invariants(price_order(lines(prices), promo=promo))


def test_random_orders_keep_all_invariants():
    rng = random.Random(20260207)
    for _ in range(500):
        n = rng.randint(1, 9)
        prices = [Decimal(rng.randint(0, 500_000)) / 100 for _ in range(n)]
        ids = [rng.randint(1, 3) for _ in range(n)]
        promo = rng.choice(
            [
                None,
                percent(rng.randint(1, 100)),
                fixed(Decimal(rng.randint(1, 1_000_000)) / 100, ids=[rng.randint(1, 3)]),
            ]
        )
        assert_invariants(price_order(lines(prices, ids), promo=promo))


def test_mixed_currencies_in_one_order_are_an_error():
    mixed = [TicketLine(1, Money("1", "KGS")), TicketLine(1, Money("1", "USD"))]
    with pytest.raises(CurrencyMismatch):
        price_order(mixed)


def test_empty_order_and_negative_price_are_errors():
    with pytest.raises(ValueError):
        price_order([])
    with pytest.raises(ValueError):
        price_order(lines(["-1"]))


@pytest.mark.parametrize(
    "build",
    [
        lambda: percent("0"),
        lambda: percent("101"),
        lambda: fixed("0"),
        lambda: fixed("-5"),
        lambda: PromoRule("weird", Decimal("5")),
        lambda: PromoRule(PERCENT, 5.5),
    ],
)
def test_bad_promo_rules_are_rejected(build):
    with pytest.raises((ValueError, TypeError)):
        build()
