import random
from decimal import Decimal
from fractions import Fraction

import pytest

from apps.sales.domain.allocation import allocate
from apps.sales.domain.money import CurrencyMismatch, Money


def test_money_adds_and_subtracts():
    assert Money("1.10") + Money("2.20") == Money("3.30")
    assert Money("5") - Money("1.50") == Money("3.50")


def test_different_currencies_cannot_be_combined():
    with pytest.raises(CurrencyMismatch):
        Money("1", "KGS") + Money("1", "USD")
    with pytest.raises(CurrencyMismatch):
        Money("1", "KGS") - Money("1", "USD")
    with pytest.raises(CurrencyMismatch):
        Money("1", "KGS") < Money("1", "USD")


def test_money_rejects_float():
    with pytest.raises(TypeError):
        Money(1.5)


@pytest.mark.parametrize("bad", ["abc", "", "NaN", "Infinity", "1e400"])
def test_money_rejects_garbage(bad):
    with pytest.raises(ValueError):
        Money(bad)


@pytest.mark.parametrize(
    "raw, expected",
    [("0.005", "0.01"), ("0.004", "0.00"), ("2.675", "2.68"), ("1", "1.00"), (5, "5.00"), ("-0.005", "-0.01")],
)
def test_money_rounds_half_up(raw, expected):
    assert Money(raw).amount == Decimal(expected)


@pytest.mark.parametrize(
    "total, weights, expected",
    [
        ("1.00", [1, 1, 1], ["0.34", "0.33", "0.33"]),
        ("0.01", [1, 1], ["0.01", "0.00"]),
        ("0.02", [1, 1, 1], ["0.01", "0.01", "0.00"]),
        ("10.00", [3, 1], ["7.50", "2.50"]),
        ("0.00", [5, 5], ["0.00", "0.00"]),
        ("5.00", [0, 2, 0], ["0.00", "5.00", "0.00"]),
        ("600.00", [2000, 2000, 1000, 1000], ["200.00", "200.00", "100.00", "100.00"]),
    ],
)
def test_allocate_examples(total, weights, expected):
    result = allocate(Decimal(total), [Decimal(w) for w in weights])
    assert result == [Decimal(x) for x in expected]
    assert sum(result) == Decimal(total)


@pytest.mark.parametrize(
    "total, weights",
    [("1.005", [1]), ("-1.00", [1]), ("1.00", [-1, 2]), ("1.00", [0, 0]), ("1.00", [])],
)
def test_allocate_rejects_bad_input(total, weights):
    with pytest.raises(ValueError):
        allocate(Decimal(total), [Decimal(w) for w in weights])


def test_allocate_random_cases_keep_the_sum_and_stay_close():
    rng = random.Random(7)
    for _ in range(1000):
        weights = [Decimal(rng.randint(0, 10000)) for _ in range(rng.randint(1, 12))]
        if sum(weights) == 0:
            continue
        cents = rng.randint(0, 10_000_000)
        result = allocate(Decimal(cents) / 100, weights)
        assert sum(result) == Decimal(cents) / 100
        assert all(share >= 0 for share in result)
        for share, weight in zip(result, weights, strict=True):
            exact = Fraction(cents) * Fraction(weight) / Fraction(sum(weights))
            assert abs(Fraction(share * 100) - exact) < 1
