import itertools
import random

import pytest

from apps.sales.domain.seats import (
    NoAdjacentSeats,
    NotEnoughSeats,
    RowSnapshot,
    SeatRef,
    SeatSnapshot,
    pick_seats,
)


def row(index, free_numbers, first=1, last=10):
    """id места = 1000 * ряд + номер, чтобы в тестах id легко читался."""
    return RowSnapshot(index, first, last, tuple(SeatRef(1000 * index + n, n) for n in free_numbers))


def snap(*rows):
    return SeatSnapshot(tuple(rows))


def where(ids):
    return [divmod(seat_id, 1000) for seat_id in ids]


def test_empty_or_fully_occupied_hall_has_not_enough_seats():
    with pytest.raises(NotEnoughSeats):
        pick_seats(snap(), 1)
    with pytest.raises(NotEnoughSeats):
        pick_seats(snap(row(1, []), row(2, [])), 2, allow_split=True)


def test_total_free_seats_less_than_requested():
    with pytest.raises(NotEnoughSeats):
        pick_seats(snap(row(1, [1, 2]), row(2, [1])), 4, allow_split=True)


def test_block_is_centered_in_the_row():
    assert where(pick_seats(snap(row(1, range(1, 11))), 2)) == [(1, 5), (1, 6)]


def test_equal_distance_prefers_lower_first_number():
    assert where(pick_seats(snap(row(1, range(1, 10), first=1, last=9)), 2)) == [(1, 4), (1, 5)]


def test_row_closer_to_stage_wins_even_with_worse_position():
    assert where(pick_seats(snap(row(1, [1, 2]), row(2, range(1, 11))), 2)) == [(1, 1), (1, 2)]


def test_row_without_a_block_is_skipped():
    result = pick_seats(snap(row(1, [1, 3, 5]), row(2, [4, 5, 6])), 3)
    assert where(result) == [(2, 4), (2, 5), (2, 6)]


def test_row_center_uses_whole_row_not_only_free_seats():
    assert where(pick_seats(snap(row(1, [1, 2, 3, 4], first=1, last=20)), 2)) == [(1, 3), (1, 4)]


def test_single_seat_is_nearest_to_center_in_nearest_row():
    assert where(pick_seats(snap(row(1, [1, 4, 9]), row(2, [5, 6])), 1)) == [(1, 4)]


def test_result_does_not_depend_on_input_order():
    ordered = snap(row(1, [1, 2, 3, 5, 6]), row(2, range(1, 11)))
    shuffled = SeatSnapshot(
        (
            RowSnapshot(2, 1, 10, tuple(reversed(row(2, range(1, 11)).free))),
            RowSnapshot(1, 1, 10, tuple(reversed(row(1, [1, 2, 3, 5, 6]).free))),
        )
    )
    assert pick_seats(ordered, 3) == pick_seats(shuffled, 3)


def test_no_adjacent_seats_without_split_and_two_rows_with_split():
    hall = snap(row(1, [1, 2, 3]), row(2, [1, 2, 3]))
    with pytest.raises(NoAdjacentSeats):
        pick_seats(hall, 4)
    assert where(pick_seats(hall, 4, allow_split=True)) == [(1, 1), (1, 2), (1, 3), (2, 3)]


def test_split_uses_as_few_rows_as_possible():
    hall = snap(row(1, [1, 2, 3]), row(2, [1, 2, 3]), row(3, [1, 2, 3]))
    assert len({r for r, _ in where(pick_seats(hall, 4, allow_split=True))}) == 2
    assert len({r for r, _ in where(pick_seats(hall, 7, allow_split=True))}) == 3


def test_split_does_not_jump_over_a_missing_row():
    with pytest.raises(NoAdjacentSeats):
        pick_seats(snap(row(1, [1, 2, 3]), row(3, [1, 2, 3])), 4, allow_split=True)


def test_split_prefers_rows_closer_to_stage_among_equal_options():
    hall = snap(row(1, [1, 2, 3]), row(2, [1, 2, 3]), row(3, [1, 2, 3]))
    assert {r for r, _ in where(pick_seats(hall, 4, allow_split=True))} == {1, 2}
    # ряды 2 и 3 дают 1 + 3 = 4 места и ближе к сцене, чем 3 и 4
    hall = snap(row(1, [1]), row(2, [1]), row(3, [1, 2, 3]), row(4, [1, 2, 3]))
    assert {r for r, _ in where(pick_seats(hall, 4, allow_split=True))} == {2, 3}


def test_split_takes_one_contiguous_block_per_row():
    hall = snap(row(1, [1, 2, 5, 6, 7]), row(2, [1, 2, 3]))
    result = where(pick_seats(hall, 5, allow_split=True))
    assert result == [(1, 5), (1, 6), (1, 7), (2, 2), (2, 3)]


def test_contiguous_block_is_preferred_even_when_split_is_allowed():
    hall = snap(row(1, [1, 2]), row(2, [4, 5, 6, 7]))
    assert pick_seats(hall, 4, allow_split=True) == pick_seats(hall, 4)


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, "2", None])
def test_quantity_must_be_a_positive_int(bad):
    with pytest.raises(ValueError):
        pick_seats(snap(row(1, [1, 2])), bad)


def test_snapshot_rejects_inconsistent_data():
    with pytest.raises(ValueError):
        RowSnapshot(1, 5, 1, ())
    with pytest.raises(ValueError):
        RowSnapshot(1, 1, 5, (SeatRef(1, 2), SeatRef(2, 2)))
    with pytest.raises(ValueError):
        RowSnapshot(1, 1, 5, (SeatRef(1, 9),))
    with pytest.raises(ValueError):
        SeatSnapshot((row(1, [1]), row(1, [2])))


def run_max(r):
    best = current = 0
    previous = None
    for seat in r.free:
        current = current + 1 if previous is not None and seat.number == previous + 1 else 1
        best, previous = max(best, current), seat.number
    return best


def oracle_min_rows(snapshot, n):
    """Перебор: наименьшее число соседних рядов, где в каждом берётся блок подряд, всего n мест."""
    rows = [r for r in snapshot.rows if r.free]
    best = None
    for i in range(len(rows)):
        for j in range(i, len(rows)):
            window = rows[i : j + 1]
            if any(b.row_index - a.row_index != 1 for a, b in zip(window, window[1:], strict=False)):
                continue
            options = [range(1, run_max(r) + 1) for r in window]
            if any(sum(combo) == n for combo in itertools.product(*options)):
                best = len(window) if best is None else min(best, len(window))
    return best


def random_hall(rng):
    rows, index = [], rng.randint(1, 3)
    for _ in range(rng.randint(1, 4)):
        width = rng.randint(2, 7)
        free = [n for n in range(1, width + 1) if rng.random() < 0.6]
        rows.append(row(index, free, first=1, last=width))
        index += rng.choice([1, 1, 2])
    return snap(*rows)


def test_random_halls_against_brute_force():
    rng = random.Random(20261208)
    for _ in range(2000):
        hall, n = random_hall(rng), rng.randint(1, 8)
        total = sum(len(r.free) for r in hall.rows)
        if total < n:
            with pytest.raises(NotEnoughSeats):
                pick_seats(hall, n, allow_split=True)
            continue
        if any(run_max(r) >= n for r in hall.rows):
            result = pick_seats(hall, n)
            places = where(result)
            assert len(places) == n and len({r for r, _ in places}) == 1
            numbers = [num for _, num in places]
            assert numbers == list(range(numbers[0], numbers[0] + n))
            nearest = min(r.row_index for r in hall.rows if run_max(r) >= n)
            assert places[0][0] == nearest
            assert pick_seats(hall, n, allow_split=True) == result
            continue
        with pytest.raises(NoAdjacentSeats):
            pick_seats(hall, n)
        expected_rows = oracle_min_rows(hall, n)
        if expected_rows is None:
            with pytest.raises(NoAdjacentSeats):
                pick_seats(hall, n, allow_split=True)
            continue
        places = where(pick_seats(hall, n, allow_split=True))
        free = {(r.row_index, s.number) for r in hall.rows for s in r.free}
        assert len(set(places)) == n and set(places) <= free
        used = sorted({r for r, _ in places})
        assert len(used) == expected_rows
        assert used == list(range(used[0], used[0] + len(used)))
        for r in used:
            nums = sorted(num for rr, num in places if rr == r)
            assert nums == list(range(nums[0], nums[0] + len(nums)))
