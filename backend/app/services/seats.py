"""Seat geometry used by the solver and planner (the verifier has its own copy)."""
import re
from dataclasses import dataclass


def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def suggest_grid(capacity: int) -> tuple[int, int]:
    """Rows x columns for a capacity: about 8 seats per row, never fewer seats than capacity."""
    if capacity <= 0:
        return 1, 1
    cols = 8 if capacity >= 24 else max(1, min(capacity, 6))
    rows = -(-capacity // cols)
    return rows, cols


@dataclass(frozen=True)
class Seat:
    room: str
    row: int
    col: int
    ground_floor: bool

    @property
    def key(self) -> tuple[str, int, int]:
        return (self.room, self.row, self.col)


def room_seats(room, empty_rows: set[int] | None = None) -> list[Seat]:
    """Usable seats of a room: within capacity (row-major), not broken, not in an empty row."""
    if room.closed:
        return []
    broken = {(int(r), int(c)) for r, c in (room.broken_seats or [])}
    empty_rows = empty_rows or set()
    out = []
    index = 0
    for r in range(1, room.rows + 1):
        for c in range(1, room.cols + 1):
            index += 1
            if index > room.capacity:
                return out
            if (r, c) in broken or r in empty_rows:
                continue
            out.append(Seat(room.name, r, c, room.ground_floor))
    return out


def max_same_course(seats: list[Seat]) -> int:
    """Most students of ONE course that fit in these seats under the gap rule.

    Seats form a bipartite grid graph (left/right, front/back neighbours), so the
    maximum independent set is exactly: seats - maximum matching (König).
    """
    by_room: dict[str, list[Seat]] = {}
    for s in seats:
        by_room.setdefault(s.room, []).append(s)
    total = 0
    for room_seats_ in by_room.values():
        present = {(s.row, s.col) for s in room_seats_}
        black = [p for p in present if (p[0] + p[1]) % 2 == 0]
        adj = {p: [q for q in ((p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)) if q in present]
               for p in black}
        match: dict[tuple[int, int], tuple[int, int]] = {}

        def augment(u, seen) -> bool:
            for v in adj[u]:
                if v in seen:
                    continue
                seen.add(v)
                if v not in match or augment(match[v], seen):
                    match[v] = u
                    return True
            return False

        matching = sum(1 for u in black if augment(u, set()))
        total += len(present) - matching
    return total
