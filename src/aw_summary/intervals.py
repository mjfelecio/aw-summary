"""Half-open intervals on the UTC timeline, expressed in integer microseconds."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from typing import TypeVar

MICROSECOND = timedelta(microseconds=1)
SECOND = 1_000_000
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
Span = tuple[int, int]
Label = TypeVar("Label")


def tick(value: datetime) -> int:
    if value.utcoffset() is None:
        raise ValueError("Expected a timezone-aware timestamp")
    return (value.astimezone(UTC) - EPOCH) // MICROSECOND


def instant(value: int) -> datetime:
    return EPOCH + value * MICROSECOND


def union(spans: Iterable[Span]) -> list[Span]:
    merged: list[Span] = []
    for start, end in sorted(spans):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def overlap(left: list[Span], right: list[Span]) -> Iterator[tuple[Span, int, int]]:
    """Intersect two sorted, internally disjoint streams including their indices."""
    i = j = 0
    while i < len(left) and j < len(right):
        start = max(left[i][0], right[j][0])
        end = min(left[i][1], right[j][1])
        if start < end:
            yield (start, end), i, j
        left_end, right_end = left[i][1], right[j][1]
        i += left_end <= right_end
        j += right_end <= left_end


def subtract(spans: list[Span], covered: list[Span]) -> list[Span]:
    """Subtract sorted disjoint coverage from sorted disjoint source intervals."""
    gaps = []
    j = 0
    for start, end in spans:
        while j < len(covered) and covered[j][0] < end:
            low, high = covered[j]
            if start < low:
                gaps.append((start, low))
            start = max(start, high)
            if high >= end:
                break
            j += 1
        if start < end:
            gaps.append((start, end))
    return gaps


def partition(records: Iterable[tuple[Span, Label]]) -> list[tuple[Span, frozenset[Label]]]:
    """Sweep event edges so simultaneous labels occupy the same time only once."""
    edges: dict[int, Counter[Label]] = defaultdict(Counter)
    for (start, end), label in records:
        edges[start][label] += 1
        edges[end][label] -= 1

    pieces: list[tuple[Span, frozenset[Label]]] = []
    active: Counter[Label] = Counter()
    previous = None
    for point, changes in sorted(edges.items()):
        if previous is not None and active:
            labels = frozenset(active)
            if pieces and pieces[-1][0][1] == previous and pieces[-1][1] == labels:
                pieces[-1] = ((pieces[-1][0][0], point), labels)
            else:
                pieces.append(((previous, point), labels))
        active.update(changes)
        active = +active
        previous = point
    return pieces


def seconds(spans: Iterable[Span]) -> float:
    return sum(end - start for start, end in spans) / SECOND
