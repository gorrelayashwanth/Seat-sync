"""Independent plan verifier.

This module deliberately does NOT import the solver or its seat helpers. It
re-reads the stored plan, rooms, registrations and confirmed rules from the
database and re-checks every hard rule on its own.
"""
from collections import Counter, defaultdict

from sqlmodel import Session, select

from ..models import Plan, Registration, Room, Rule, SeatAssignment, iso, utcnow
from ..rules_schema import RuleSpec


def _expected_registrations(session: Session, exam_date: str, exam_session: str) -> tuple[dict, set]:
    regs = session.exec(
        select(Registration).where(Registration.exam_date == exam_date,
                                   Registration.exam_session == exam_session,
                                   Registration.status == "confirmed")
    ).all()
    per_roll = Counter(r.roll_number for r in regs)
    clashed = {r.roll_number for r in regs if per_roll[r.roll_number] > 1}
    return {r.registration_id: r for r in regs if r.roll_number not in clashed}, clashed


def _usable_positions(room: Room) -> set[tuple[int, int]]:
    """Positions (row, col) that exist within capacity and are not broken."""
    broken = {(int(a), int(b)) for a, b in (room.broken_seats or [])}
    positions = set()
    n = 0
    for r in range(1, room.rows + 1):
        for c in range(1, room.cols + 1):
            n += 1
            if n <= room.capacity and (r, c) not in broken:
                positions.add((r, c))
    return positions


def verify_assignments(session: Session, exam_date: str, exam_session: str,
                       assignments: list[SeatAssignment]) -> dict:
    violations: list[dict] = []

    def add(rule: str, message: str, **extra):
        violations.append({"rule": rule, "message": message, **extra})

    expected, clashed = _expected_registrations(session, exam_date, exam_session)
    rooms = {r.name: r for r in session.exec(select(Room)).all()}
    rules = []
    for rule in session.exec(select(Rule).where(Rule.status == "confirmed")).all():
        try:
            rules.append(RuleSpec.model_validate(rule.spec))
        except Exception:  # an unreadable stored rule is itself a problem
            add("rule_unreadable", f"Confirmed rule #{rule.id} could not be read.")

    # 1. Every confirmed registration has exactly one seat; nobody extra is seated.
    per_reg = Counter(a.registration_id for a in assignments)
    for reg_id, reg in expected.items():
        n = per_reg.get(reg_id, 0)
        if n == 0:
            add("one_seat_each", f"{reg.roll_number} ({reg.course_code}) has no seat.", roll_number=reg.roll_number)
        elif n > 1:
            add("one_seat_each", f"{reg.roll_number} has {n} seats.", roll_number=reg.roll_number)
    for reg_id in per_reg:
        if reg_id not in expected:
            a = next(x for x in assignments if x.registration_id == reg_id)
            add("not_confirmed", f"{a.roll_number} is seated but has no confirmed, clash-free registration "
                                 f"for this session.", roll_number=a.roll_number)
    if clashed:
        add("clash", f"{len(clashed)} roll number(s) have two exams in this session and cannot be planned.",
            roll_numbers=sorted(clashed))

    # 2. No seat holds two students.
    seat_count = Counter((a.room_name, a.row, a.col) for a in assignments)
    for (room, row, col), n in seat_count.items():
        if n > 1:
            add("double_booked", f"Room {room} row {row} seat {col} has {n} students.", room=room, row=row, col=col)

    # 3. Rooms open, seats usable, capacity respected, reserved rows empty.
    empty_rows: dict[str, set[int]] = defaultdict(set)
    for spec in rules:
        if spec.kind == "leave_row_empty":
            for rn in spec.rooms:
                empty_rows[rn].add(spec.row)
    per_room = Counter(a.room_name for a in assignments)
    for a in assignments:
        room = rooms.get(a.room_name)
        where = f"Room {a.room_name} row {a.row} seat {a.col}"
        if room is None:
            add("unknown_room", f"{where}: the room does not exist.", roll_number=a.roll_number)
            continue
        if room.closed:
            add("closed_room", f"{a.roll_number} is seated in closed room {a.room_name}.",
                roll_number=a.roll_number, room=a.room_name)
        elif (a.row, a.col) not in _usable_positions(room):
            add("unusable_seat", f"{where} is broken or does not exist.", roll_number=a.roll_number,
                room=a.room_name, row=a.row, col=a.col)
        if a.row in empty_rows.get(a.room_name, ()):
            add("rule:leave_row_empty", f"{where} is in a row that must stay empty.", roll_number=a.roll_number)
        if room.ground_floor is False and a.accessible:
            add("accessible_ground_floor", f"{a.roll_number} needs an accessible seat but is in {a.room_name}, "
                                           f"which is not on the ground floor.", roll_number=a.roll_number)
    for name, n in per_room.items():
        room = rooms.get(name)
        if room is not None and n > room.capacity:
            add("capacity", f"Room {name} has {n} students for {room.capacity} seats.", room=name)

    # Accessible flag must match the registration, not just the stored seat row.
    for a in assignments:
        reg = expected.get(a.registration_id)
        if reg is not None and reg.needs_accessible_seat:
            room = rooms.get(a.room_name)
            if room is not None and not room.ground_floor and not a.accessible:
                add("accessible_ground_floor", f"{a.roll_number} needs an accessible seat but is in "
                                               f"{a.room_name}, which is not on the ground floor.",
                    roll_number=a.roll_number)
        if reg is not None and reg.course_code != a.course_code:
            add("course_mismatch", f"{a.roll_number} is seated as {a.course_code} but registered for "
                                   f"{reg.course_code}.", roll_number=a.roll_number)

    # 4. No same-course neighbours (left/right, front/back) + rule-based neighbour checks.
    at = {(a.room_name, a.row, a.col): a for a in assignments}
    diag_all = any(s.kind == "no_diagonal" and not s.course for s in rules)
    diag_courses = {s.course for s in rules if s.kind == "no_diagonal" and s.course}
    pairs_rules = [tuple(s.courses) for s in rules if s.kind == "not_adjacent_courses"]
    for (room, row, col), a in at.items():
        for dr, dc in ((0, 1), (1, 0)):
            b = at.get((room, row + dr, col + dc))
            if b is None:
                continue
            if a.course_code == b.course_code:
                add("same_course_adjacent", f"{a.roll_number} and {b.roll_number} ({a.course_code}) sit next to "
                                            f"each other in Room {room}.", roll_numbers=[a.roll_number, b.roll_number])
            for p, q in pairs_rules:
                if {a.course_code, b.course_code} == {p, q}:
                    add("rule:not_adjacent_courses", f"{a.roll_number} ({a.course_code}) and {b.roll_number} "
                                                     f"({b.course_code}) sit next to each other in Room {room}.",
                        roll_numbers=[a.roll_number, b.roll_number])
        for dr, dc in ((1, 1), (1, -1)):
            b = at.get((room, row + dr, col + dc))
            if b is not None and a.course_code == b.course_code and (diag_all or a.course_code in diag_courses):
                add("rule:no_diagonal", f"{a.roll_number} and {b.roll_number} ({a.course_code}) sit diagonally "
                                        f"next to each other in Room {room}.",
                    roll_numbers=[a.roll_number, b.roll_number])

    # 5. Other confirmed rules.
    for spec in rules:
        if spec.kind == "avoid_room":
            for a in assignments:
                if a.course_code == spec.course and a.room_name in spec.rooms:
                    add("rule:avoid_room", f"{a.roll_number} ({a.course_code}) is in Room {a.room_name}, "
                                           f"which this course must avoid.", roll_number=a.roll_number)
        elif spec.kind == "only_rooms":
            for a in assignments:
                if a.course_code == spec.course and a.room_name not in spec.rooms:
                    add("rule:only_rooms", f"{a.roll_number} ({a.course_code}) is in Room {a.room_name}, outside "
                                           f"its allowed rooms.", roll_number=a.roll_number)
        elif spec.kind == "max_per_room":
            for name, n in per_room.items():
                if (not spec.rooms or name in spec.rooms) and n > spec.max_students:
                    add("rule:max_per_room", f"Room {name} has {n} students; the rule allows {spec.max_students}.",
                        room=name)

    by_rule = Counter(v["rule"] for v in violations)
    return {
        "ok": not violations,
        "violation_count": len(violations),
        "by_rule": dict(by_rule),
        "violations": violations[:200],
        "checked": {
            "students_expected": len(expected),
            "students_seated": len(per_reg),
            "rooms_used": len(per_room),
            "confirmed_rules": len(rules),
        },
        "checked_at": iso(utcnow()),
    }


def verify_plan(session: Session, plan: Plan) -> dict:
    assignments = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id)).all()
    return verify_assignments(session, plan.exam_date, plan.exam_session, list(assignments))
