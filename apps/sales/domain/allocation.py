"""Распределение суммы по весам методом наибольшего остатка."""
from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from fractions import Fraction


def _to_cents(total: Decimal) -> int:
    cents = Decimal(total) * 100
    if cents != cents.to_integral_value():
        raise ValueError("Сумма должна быть кратна 0,01.")
    return int(cents)


def allocate(total: Decimal, weights: Sequence[Decimal]) -> list[Decimal]:
    """Делит total между позициями пропорционально weights так, что сумма долей ровно равна total.

    Целые копейки получают все; оставшиеся копейки отдаются позициям с наибольшим дробным остатком,
    при равенстве остатков раньше идёт позиция с меньшим номером (результат детерминирован).
    """
    total_cents = _to_cents(total)
    if total_cents < 0:
        raise ValueError("Сумма не может быть отрицательной.")
    if any(Fraction(w) < 0 for w in weights):
        raise ValueError("Веса не могут быть отрицательными.")
    if not weights:
        if total_cents == 0:
            return []
        raise ValueError("Нечего распределять: нет позиций.")
    weight_sum = sum(Fraction(w) for w in weights)
    if weight_sum == 0:
        if total_cents == 0:
            return [Decimal("0.00")] * len(weights)
        raise ValueError("Все веса нулевые, распределить ненулевую сумму нельзя.")
    raw = [Fraction(total_cents) * Fraction(w) / weight_sum for w in weights]
    shares = [r.numerator // r.denominator for r in raw]
    leftover = total_cents - sum(shares)
    by_remainder = sorted(range(len(raw)), key=lambda i: (-(raw[i] - shares[i]), i))
    for i in by_remainder[:leftover]:
        shares[i] += 1
    return [Decimal(cents).scaleb(-2).quantize(Decimal("0.01")) for cents in shares]
