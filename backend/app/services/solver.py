"""CP-SAT seating solver.

Students of the same course are interchangeable, so the model decides which
*group* sits in each seat, where a group is (course, needs_accessible_seat).
Students are filled into their group's seats afterwards by the planner.
The language model never calls this with seats of its own: it only ever
produces structured changes that code applies.
"""
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from ortools.sat.python import cp_model

from ..rules_schema import RuleSpec
from .seats import Seat, max_same_course, natural_key

Group = tuple[str, bool]  # (course_code, accessible)
SeatKey = tuple[str, int, int]


@dataclass
class SolveRequest:
    seats: list[Seat]
    groups: dict[Group, int]
    rules: list[RuleSpec] = field(default_factory=list)
    mode: str = "compact"  # compact | spread
    fixed: dict[SeatKey, Group] = field(default_factory=dict)  # must keep
    prefer: dict[SeatKey, Group] = field(default_factory=dict)  # keep if possible (minimise moves)
    time_limit: float = 20.0
    seed: int = 7
    workers: int = 8


@dataclass
class SolveResult:
    status: str  # optimal | feasible | infeasible | unknown | model_invalid
    seat_groups: dict[SeatKey, Group]
    seconds: float
    rooms_used: int = 0
    kept: int = 0

    @property
    def ok(self) -> bool:
        return self.status in ("optimal", "feasible")


def neighbours(seats: list[Seat], diagonal: bool = False) -> list[tuple[SeatKey, SeatKey]]:
    present = {s.key for s in seats}
    pairs = []
    deltas = [(0, 1), (1, 0)] + ([(1, 1), (1, -1)] if diagonal else [])
    for s in seats:
        for dr, dc in deltas:
            t = (s.room, s.row + dr, s.col + dc)
            if t in present:
                pairs.append((s.key, t))
    return pairs


def solve(req: SolveRequest) -> SolveResult:
    start = time.perf_counter()
    model = cp_model.CpModel()
    seats = sorted(req.seats, key=lambda s: (natural_key(s.room), s.row, s.col))
    groups = {g: n for g, n in req.groups.items() if n > 0}
    courses = sorted({g[0] for g in groups})
    rooms = sorted({s.room for s in seats}, key=natural_key)
    seats_in_room: dict[str, list[Seat]] = defaultdict(list)
    for s in seats:
        seats_in_room[s.room].append(s)

    avoid: dict[str, set[str]] = defaultdict(set)
    only: dict[str, set[str]] = {}
    diag_courses: set[str] = set()
    diag_all = False
    room_max: dict[str, int] = {}
    course_pairs: list[tuple[str, str]] = []
    for rule in req.rules:
        if rule.kind == "avoid_room":
            avoid[rule.course].update(rule.rooms)
        elif rule.kind == "only_rooms":
            only[rule.course] = only.get(rule.course, set(rule.rooms)) & set(rule.rooms)
        elif rule.kind == "no_diagonal":
            if rule.course:
                diag_courses.add(rule.course)
            else:
                diag_all = True
        elif rule.kind == "max_per_room":
            for r in (rule.rooms or rooms):
                room_max[r] = min(room_max.get(r, rule.max_students), rule.max_students)
        elif rule.kind == "not_adjacent_courses":
            course_pairs.append((rule.courses[0], rule.courses[1]))
        # leave_row_empty is applied by the planner when it builds the seat list

    def allowed(seat: Seat, g: Group) -> bool:
        course, acc = g
        if acc and not seat.ground_floor:
            return False
        if seat.room in avoid.get(course, ()):
            return False
        if course in only and seat.room not in only[course]:
            return False
        return True

    x: dict[tuple[SeatKey, Group], cp_model.IntVar] = {}
    for s in seats:
        for g in groups:
            if allowed(s, g):
                x[(s.key, g)] = model.NewBoolVar(f"x_{s.room}_{s.row}_{s.col}_{g[0]}_{int(g[1])}")

    by_seat: dict[SeatKey, list] = defaultdict(list)
    by_seat_course: dict[tuple[SeatKey, str], list] = defaultdict(list)
    by_group: dict[Group, list] = defaultdict(list)
    for (sk, g), v in x.items():
        by_seat[sk].append(v)
        by_seat_course[(sk, g[0])].append(v)
        by_group[g].append(v)

    for sk, vs in by_seat.items():
        model.Add(sum(vs) <= 1)
    for g, n in groups.items():
        model.Add(sum(by_group[g]) == n)

    # Hard rule: no same-course neighbours left/right or front/back.
    orth = neighbours(seats)
    diag_pairs = [p for p in neighbours(seats, diagonal=True) if p not in set(orth)] if (diag_all or diag_courses) else []
    for a, b in orth:
        for c in courses:
            va, vb = by_seat_course.get((a, c), []), by_seat_course.get((b, c), [])
            if va and vb:
                model.Add(sum(va) + sum(vb) <= 1)
    for a, b in diag_pairs:
        for c in courses:
            if diag_all or c in diag_courses:
                va, vb = by_seat_course.get((a, c), []), by_seat_course.get((b, c), [])
                if va and vb:
                    model.Add(sum(va) + sum(vb) <= 1)
    for c1, c2 in course_pairs:
        for a, b in orth:
            for p, q in ((c1, c2), (c2, c1)):
                va, vb = by_seat_course.get((a, p), []), by_seat_course.get((b, q), [])
                if va and vb:
                    model.Add(sum(va) + sum(vb) <= 1)

    # Fixed seats (stage 1 of re-planning).
    for sk, g in req.fixed.items():
        v = x.get((sk, g))
        if v is None:
            return SolveResult("infeasible", {}, time.perf_counter() - start)
        model.Add(v == 1)

    # Room usage and loads.
    used = {r: model.NewBoolVar(f"used_{r}") for r in rooms}
    loads = {}
    for r in rooms:
        occ = [v for s in seats_in_room[r] for v in by_seat[s.key]]
        load = sum(occ) if occ else 0
        loads[r] = load
        for s in seats_in_room[r]:
            if by_seat[s.key]:
                model.Add(sum(by_seat[s.key]) <= used[r])
        if r in room_max:
            model.Add(load <= room_max[r])
        if occ:
            model.Add(load >= used[r])

    # Course spread across rooms (fewer splits keeps roll numbers together).
    presence = []
    for c in courses:
        course_z, best_room = [], 0
        for r in rooms:
            vs = [v for s in seats_in_room[r] for v in by_seat_course.get((s.key, c), [])]
            if vs:
                z = model.NewBoolVar(f"z_{c}_{r}")
                for v in vs:
                    model.Add(v <= z)
                course_z.append(z)
                # Upper bound on how many of this course one room can take (exact for the gap rule).
                usable = [s for s in seats_in_room[r] if by_seat_course.get((s.key, c))]
                best_room = max(best_room, max_same_course(usable))
        n_c = sum(n for g, n in groups.items() if g[0] == c)
        if course_z and best_room:
            # Valid lower bound: the course needs at least this many rooms. Helps prove optimality fast.
            model.Add(sum(course_z) >= -(-n_c // best_room))
        presence.extend(course_z)

    kept_terms = []
    for sk, g in req.prefer.items():
        v = x.get((sk, g))
        if v is not None:
            kept_terms.append(v)
            model.AddHint(v, 1)

    total = sum(groups.values())
    objective = []
    if kept_terms:
        objective.append(-1_000_000 * sum(kept_terms))
    if req.mode == "spread":
        max_load = model.NewIntVar(0, max(total, 1), "max_load")
        for r in rooms:
            model.Add(loads[r] <= max_load)
        objective.append(10_000 * max_load)
    else:
        objective.append(10_000 * sum(used.values()))
    objective.append(sum(presence))
    model.Minimize(sum(objective))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = req.time_limit
    solver.parameters.random_seed = req.seed
    solver.parameters.num_search_workers = req.workers
    code = solver.Solve(model)
    names = {cp_model.OPTIMAL: "optimal", cp_model.FEASIBLE: "feasible", cp_model.INFEASIBLE: "infeasible",
             cp_model.MODEL_INVALID: "model_invalid", cp_model.UNKNOWN: "unknown"}
    status = names.get(code, "unknown")
    elapsed = round(time.perf_counter() - start, 3)
    if status not in ("optimal", "feasible"):
        return SolveResult(status, {}, elapsed)
    seat_groups = {sk: g for (sk, g), v in x.items() if solver.Value(v)}
    kept = sum(1 for v in kept_terms if solver.Value(v))
    rooms_used = sum(1 for r in rooms if solver.Value(used[r]))
    return SolveResult(status, seat_groups, elapsed, rooms_used=rooms_used, kept=kept)


def fill_students(seat_groups: dict[SeatKey, Group], students: dict[Group, list[dict]],
                  previous: Optional[dict[str, SeatKey]] = None) -> dict[str, SeatKey]:
    """Put students into their group's seats.

    Students whose previous seat still holds their group keep it; the rest fill
    the remaining seats in roll-number order (room, row, seat order).
    Returns registration_id -> seat key.
    """
    previous = previous or {}
    seats_for: dict[Group, list[SeatKey]] = defaultdict(list)
    for sk, g in seat_groups.items():
        seats_for[g].append(sk)
    out: dict[str, SeatKey] = {}
    for g, members in students.items():
        free = sorted(seats_for.get(g, []), key=lambda k: (natural_key(k[0]), k[1], k[2]))
        taken = set()
        waiting = []
        for st in sorted(members, key=lambda m: (natural_key(m["roll_number"]), m["registration_id"])):
            old = previous.get(st["registration_id"])
            if old is not None and old in free and old not in taken:
                out[st["registration_id"]] = old
                taken.add(old)
            else:
                waiting.append(st)
        remaining = [k for k in free if k not in taken]
        for st, sk in zip(waiting, remaining):
            out[st["registration_id"]] = sk
    return out
