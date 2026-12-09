"""Подбор мест по снимку зала (правила 44-45). Чистая функция: без БД и без случайности."""
from __future__ import annotations

from dataclasses import dataclass


class NotEnoughSeats(Exception):
    """Свободных мест в секции меньше, чем нужно."""


class NoAdjacentSeats(Exception):
    """Нужное число мест подряд (или в соседних рядах) подобрать нельзя."""


@dataclass(frozen=True)
class SeatRef:
    seat_id: int
    number: int


@dataclass(frozen=True)
class RowSnapshot:
    """Ряд: крайние номера мест ряда (для центра) и свободные места."""

    row_index: int
    first_number: int
    last_number: int
    free: tuple[SeatRef, ...]

    def __post_init__(self) -> None:
        if self.first_number > self.last_number:
            raise ValueError("first_number больше last_number.")
        free = tuple(sorted(self.free, key=lambda seat: seat.number))
        numbers = [seat.number for seat in free]
        if len(set(numbers)) != len(numbers):
            raise ValueError("Номера мест в ряду повторяются.")
        if numbers and (numbers[0] < self.first_number or numbers[-1] > self.last_number):
            raise ValueError("Свободное место вне границ ряда.")
        object.__setattr__(self, "free", free)


@dataclass(frozen=True)
class SeatSnapshot:
    """Неизменяемый снимок свободных мест секции."""

    rows: tuple[RowSnapshot, ...]

    def __post_init__(self) -> None:
        rows = tuple(sorted(self.rows, key=lambda row: row.row_index))
        indexes = [row.row_index for row in rows]
        if len(set(indexes)) != len(indexes):
            raise ValueError("Ряды с одинаковым row_index.")
        object.__setattr__(self, "rows", rows)


def _runs(row: RowSnapshot) -> list[list[SeatRef]]:
    runs: list[list[SeatRef]] = []
    current: list[SeatRef] = []
    for seat in row.free:
        if current and seat.number != current[-1].number + 1:
            runs.append(current)
            current = []
        current.append(seat)
    if current:
        runs.append(current)
    return runs


def _max_run(row: RowSnapshot) -> int:
    return max((len(run) for run in _runs(row)), default=0)


def _best_block(row: RowSnapshot, size: int) -> tuple[SeatRef, ...] | None:
    """Блок из size подряд идущих свободных мест, центр которого ближе всего к центру ряда."""
    candidates = [
        tuple(run[i : i + size]) for run in _runs(row) for i in range(len(run) - size + 1)
    ]
    if not candidates:
        return None
    span = row.first_number + row.last_number
    return min(
        candidates,
        key=lambda block: (abs(2 * block[0].number + size - 1 - span), block[0].number),
    )


def _consecutive(rows: list[RowSnapshot]) -> bool:
    return all(b.row_index - a.row_index == 1 for a, b in zip(rows, rows[1:], strict=False))


def _pick_split(snapshot: SeatSnapshot, quantity: int) -> tuple[int, ...]:
    rows = [row for row in snapshot.rows if row.free]
    for k in range(2, min(len(rows), quantity) + 1):
        for start in range(len(rows) - k + 1):
            window = rows[start : start + k]
            if not _consecutive(window):
                continue
            if sum(_max_run(row) for row in window) < quantity:
                continue
            remaining, picked = quantity, []
            for position, row in enumerate(window):
                rows_after = len(window) - position - 1
                size = min(_max_run(row), remaining - rows_after)
                picked.extend(_best_block(row, size) or ())
                remaining -= size
            return tuple(seat.seat_id for seat in picked)
    raise NoAdjacentSeats("Нет нужного числа мест подряд даже в соседних рядах.")


def pick_seats(snapshot: SeatSnapshot, quantity: int, *, allow_split: bool = False) -> tuple[int, ...]:
    """Возвращает id мест (по рядам и номерам). Один и тот же снимок всегда даёт один результат."""
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        raise ValueError("quantity должно быть целым числом не меньше 1.")
    if sum(len(row.free) for row in snapshot.rows) < quantity:
        raise NotEnoughSeats("Свободных мест меньше, чем нужно.")
    for row in snapshot.rows:  # ряды отсортированы: сначала ближние к сцене
        block = _best_block(row, quantity)
        if block:
            return tuple(seat.seat_id for seat in block)
    if not allow_split:
        raise NoAdjacentSeats("Нет нужного числа мест подряд в одном ряду.")
    return _pick_split(snapshot, quantity)
