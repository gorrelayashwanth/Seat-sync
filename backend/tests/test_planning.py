"""Solver + independent verifier + re-planning, with measured numbers only."""
from sqlmodel import select

from app.models import Plan, Registration, Room, Rule, SeatAssignment
from app.rules_schema import RuleSpec
from app.services.planner import generate, replan
from app.services.verifier import verify_assignments, verify_plan

DATE, SESSION = "2027-04-17", "FN"


def seats_of(session, plan_id):
    return {a.registration_id: (a.room_name, a.row, a.col)
            for a in session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan_id))}


def test_demo_plan_has_zero_violations(session, demo_regs):
    out = generate(session, DATE, SESSION, "compact", "test", "examcell")
    assert out["ok"], out
    plan = session.get(Plan, out["plan_id"])
    result = verify_plan(session, plan)  # independent re-check from the stored rows
    assert result["ok"], result["violations"][:5]
    assert result["checked"]["students_seated"] == 150
    # Accessible students are on the ground floor.
    rooms = {r.name: r for r in session.exec(select(Room))}
    acc = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id,
                                                    SeatAssignment.accessible == True)).all()  # noqa: E712
    assert len(acc) == 3 and all(rooms[a.room_name].ground_floor for a in acc)
    # 150 students need at least 4 rooms of 40.
    assert plan.stats["rooms_used"] == 4


def test_spread_evenly_uses_all_rooms(session, demo_regs):
    out = generate(session, DATE, SESSION, "spread", "test", "examcell")
    assert out["ok"], out
    plan = session.get(Plan, out["plan_id"])
    assert plan.violation_count == 0
    assert plan.stats["per_room"] == {"201": 30, "202": 30, "203": 30, "204": 30, "205": 30}


def test_verifier_catches_broken_plans(session, demo_regs):
    out = generate(session, DATE, SESSION, "spread", "test", "examcell")
    stored = list(session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == out["plan_id"])))
    snapshot = [a.model_dump(exclude={"id"}) for a in stored]
    rows = [SeatAssignment(**d) for d in snapshot]
    assert verify_assignments(session, DATE, SESSION, rows)["ok"]

    def clone(a, **kw):
        return SeatAssignment(**{**a.model_dump(exclude={"id"}), **kw})

    # 1. Two students on one seat.
    broken = [clone(a) for a in rows]
    broken[1].room_name, broken[1].row, broken[1].col = broken[0].room_name, broken[0].row, broken[0].col
    res = verify_assignments(session, DATE, SESSION, broken)
    assert not res["ok"] and "double_booked" in res["by_rule"]

    # 2. Same course side by side.
    a = rows[0]
    neighbour = next(x for x in rows if x.course_code == a.course_code and x is not a)
    broken = [clone(x) for x in rows if x is not neighbour]
    target_col = a.col + 1 if a.col < 8 else a.col - 1
    broken = [x for x in broken if not (x.room_name == a.room_name and x.row == a.row and x.col == target_col)]
    broken.append(clone(neighbour, room_name=a.room_name, row=a.row, col=target_col))
    res = verify_assignments(session, DATE, SESSION, broken)
    assert "same_course_adjacent" in res["by_rule"]

    # 3. A student missing, and a student in a broken seat.
    room = session.exec(select(Room).where(Room.name == rows[5].room_name)).one()
    room.broken_seats = [[rows[5].row, rows[5].col]]
    session.add(room)
    session.commit()
    res = verify_assignments(session, DATE, SESSION, [clone(x) for x in rows[1:]])
    assert "one_seat_each" in res["by_rule"] and "unusable_seat" in res["by_rule"]

    # 4. Accessible student upstairs.
    acc = next(x for x in rows if x.accessible)
    upstairs = [clone(x) for x in rows if x is not acc] + [clone(acc, room_name="205", row=5, col=8)]
    res = verify_assignments(session, DATE, SESSION, upstairs)
    assert "accessible_ground_floor" in res["by_rule"]


def test_tampered_stored_plan_cannot_be_submitted(examcell, session, demo_regs):
    out = examcell.post("/api/plans/generate", json={"exam_date": DATE, "exam_session": SESSION}).json()
    a, b = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == out["plan_id"])).all()[:2]
    b.room_name, b.row, b.col = a.room_name, a.row, a.col
    session.add(b)
    session.commit()
    r = examcell.post(f"/api/plans/{out['plan_id']}/submit")
    assert r.status_code == 409 and "violation" in r.json()["detail"]


def test_closing_room_204_reseats_everyone(session, demo_regs):
    out = generate(session, DATE, SESSION, "spread", "test", "examcell")
    base = session.get(Plan, out["plan_id"])
    before = seats_of(session, base.id)
    in_204 = {rid for rid, s in before.items() if s[0] == "204"}
    assert len(in_204) == 30

    room = session.exec(select(Room).where(Room.name == "204")).one()
    room.closed = True
    session.add(room)
    session.commit()
    assert not verify_plan(session, base)["ok"]  # the old plan is now invalid

    res = replan(session, base, "test", "examcell", "Room 204 has no power")
    assert res["ok"], res
    new = session.get(Plan, res["plan_id"])
    assert new.violation_count == 0 and verify_plan(session, new)["ok"]
    after = seats_of(session, new.id)
    assert set(after) == set(before)
    assert not any(s[0] == "204" for s in after.values())
    true_moved = sum(1 for rid in before if before[rid] != after[rid])
    assert new.stats["moved"] == true_moved  # reported number equals the measured one
    assert new.stats["not_moved"] == 150 - true_moved
    assert true_moved >= 30  # everyone from 204 had to move
    print(f"\nRoom 204 closed: stage {new.stats['stage']}, moved {true_moved}, not moved {150 - true_moved}, "
          f"solve {new.stats['solve_seconds']} s")


def test_cancel_and_late_registration_replan(session, demo_regs):
    out = generate(session, DATE, SESSION, "compact", "test", "examcell")
    base = session.get(Plan, out["plan_id"])
    reg = session.exec(select(Registration).where(Registration.roll_number == "CS005")).one()
    reg.status = "cancelled"
    session.add(reg)
    session.add(Registration(registration_id="REG999001", version=1, roll_number="CS151", full_name="Late Student",
                             email="cs151@example.com", date_of_birth="2006-02-02", branch="CSE",
                             course_code="NOC-CS01", course_name="Programming in Java", exam_date=DATE,
                             exam_session=SESSION))
    session.commit()
    res = replan(session, base, "test", "examcell", "late + cancel")
    assert res["ok"] and res["stage"] == 1, res
    new = session.get(Plan, res["plan_id"])
    assert new.violation_count == 0
    assert new.stats["added"] == 1 and new.stats["removed"] == 1 and new.stats["moved"] == 0


def test_seat_shortage_explains_and_makes_no_plan(session, demo_regs):
    for name in ("203", "204", "205"):
        room = session.exec(select(Room).where(Room.name == name)).one()
        room.closed = True
        session.add(room)
    session.commit()
    out = generate(session, DATE, SESSION, "compact", "test", "examcell")
    assert not out["ok"]
    text = " ".join(out["explanation"]["reasons"])
    assert "70 seats short" in text  # 150 students, 80 seats
    assert any("Add 2 more rooms" in s for s in out["explanation"]["suggestions"])
    assert session.exec(select(Plan)).all() == []


def test_gap_rule_explanation(session, demo_regs):
    # Only one course, 60 students, 80 seats: the gap rule allows 20 per 40-seat room.
    for reg in session.exec(select(Registration)).all():
        reg.course_code = "NOC-CS01"
        session.add(reg)
    for name in ("203", "204", "205"):
        room = session.exec(select(Room).where(Room.name == name)).one()
        room.closed = True
        session.add(room)
    session.commit()
    regs = session.exec(select(Registration)).all()
    for reg in regs[60:]:
        reg.status = "cancelled"
        session.add(reg)
    session.commit()
    out = generate(session, DATE, SESSION, "compact", "test", "examcell")
    assert not out["ok"]
    assert any("gap rule allows at most 40" in r for r in out["explanation"]["reasons"]), out


def test_clash_is_reported_not_planned(session, demo_regs):
    session.add(Registration(registration_id="REG999002", version=1, roll_number="CS001", full_name="x",
                             email="cs001@example.com", date_of_birth="2006-01-01", branch="CSE",
                             course_code="NOC-IT01", course_name="DBMS", exam_date=DATE, exam_session=SESSION))
    session.commit()
    out = generate(session, DATE, SESSION, "compact", "test", "examcell")
    assert not out["ok"] and out["kind"] == "clash"
    assert out["clashes"][0]["roll_number"] == "CS001"


def test_confirmed_rule_is_respected(session, demo_regs):
    spec = RuleSpec(kind="avoid_room", course="NOC-CS01", rooms=["201"])
    session.add(Rule(text="no java in 201", spec=spec.model_dump(), status="confirmed"))
    spec2 = RuleSpec(kind="leave_row_empty", rooms=["202"], row=1)
    session.add(Rule(text="front row empty in 202", spec=spec2.model_dump(), status="confirmed"))
    session.commit()
    out = generate(session, DATE, SESSION, "compact", "test", "examcell")
    assert out["ok"], out
    rows = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == out["plan_id"])).all()
    assert not any(a.course_code == "NOC-CS01" and a.room_name == "201" for a in rows)
    assert not any(a.room_name == "202" and a.row == 1 for a in rows)
    assert session.get(Plan, out["plan_id"]).violation_count == 0
