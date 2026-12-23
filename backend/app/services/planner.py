"""Plan generation and re-planning: solver assigns, verifier checks, nothing is guessed."""
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Optional

from sqlmodel import Session, select

from ..config import get_settings
from ..models import ChangeLog, Plan, Registration, Room, Rule, SeatAssignment, utcnow
from ..rules_schema import RuleSpec
from . import events
from .seats import Seat, max_same_course, natural_key, room_seats
from .solver import SolveRequest, fill_students, solve
from .verifier import verify_assignments

ACTIVE_STATUSES = ("draft", "pending_approval", "published")


@dataclass
class Context:
    exam_date: str
    exam_session: str
    regs: dict[str, Registration]
    clashes: list[dict]
    rooms: list[Room]
    rules: list[tuple[Rule, RuleSpec]]
    seats: list[Seat] = field(default_factory=list)

    @property
    def specs(self) -> list[RuleSpec]:
        return [s for _, s in self.rules]

    def groups(self) -> dict[tuple[str, bool], int]:
        return dict(Counter((r.course_code, bool(r.needs_accessible_seat)) for r in self.regs.values()))

    def students_by_group(self) -> dict[tuple[str, bool], list[dict]]:
        out = defaultdict(list)
        for r in self.regs.values():
            out[(r.course_code, bool(r.needs_accessible_seat))].append(
                {"registration_id": r.registration_id, "roll_number": r.roll_number})
        return out


def load_context(session: Session, exam_date: str, exam_session: str) -> Context:
    regs = session.exec(select(Registration).where(
        Registration.exam_date == exam_date, Registration.exam_session == exam_session,
        Registration.status == "confirmed")).all()
    per_roll = defaultdict(list)
    for r in regs:
        per_roll[r.roll_number].append(r)
    clashes = [{"roll_number": roll, "courses": sorted(x.course_code for x in items)}
               for roll, items in per_roll.items() if len(items) > 1]
    clashed = {c["roll_number"] for c in clashes}
    rooms = sorted(session.exec(select(Room)).all(), key=lambda r: natural_key(r.name))
    rules = []
    for rule in session.exec(select(Rule).where(Rule.status == "confirmed")).all():
        rules.append((rule, RuleSpec.model_validate(rule.spec)))
    ctx = Context(exam_date, exam_session,
                  {r.registration_id: r for r in regs if r.roll_number not in clashed},
                  sorted(clashes, key=lambda c: natural_key(c["roll_number"])), rooms, rules)
    empty_rows = defaultdict(set)
    for spec in ctx.specs:
        if spec.kind == "leave_row_empty":
            for rn in spec.rooms:
                empty_rows[rn].add(spec.row)
    for room in rooms:
        ctx.seats.extend(room_seats(room, empty_rows.get(room.name)))
    return ctx


# ---------------------------------------------------------------- explanations

def _gap_capacity(seats: list[Seat]) -> int:
    """Most students of one course these seats can take under the gap rule (exact)."""
    return max_same_course(seats)


def explain_infeasible(ctx: Context, mode: str, solver_status: str) -> dict:
    reasons, fixes = [], []
    n = len(ctx.regs)
    usable = len(ctx.seats)
    open_rooms = [r for r in ctx.rooms if not r.closed]
    avg_room = max(1, round(usable / max(1, len({s.room for s in ctx.seats})))) if ctx.seats else 40
    if n > usable:
        short = n - usable
        more = math.ceil(short / avg_room)
        reasons.append(f"{short} seats short: {n} students but only {usable} usable seats in "
                       f"{len(open_rooms)} open room(s).")
        fixes.append(f"Add {more} more room{'s' if more > 1 else ''} (about {avg_room} seats each), "
                     f"reopen a closed room, or repair broken seats.")
    acc = sum(1 for r in ctx.regs.values() if r.needs_accessible_seat)
    ground = [s for s in ctx.seats if s.ground_floor]
    if acc > len(ground):
        reasons.append(f"{acc} students need an accessible seat but only {len(ground)} ground-floor seats are usable.")
        fixes.append("Mark another open room as ground floor, or reopen a ground-floor room.")
    elif acc and _gap_capacity(ground) == 0:
        reasons.append("No usable ground-floor seats for students who need an accessible seat.")
        fixes.append("Open a ground-floor room.")
    per_course = Counter(r.course_code for r in ctx.regs.values())
    for course, count in per_course.most_common():
        allowed = ctx.seats
        for spec in ctx.specs:
            if spec.kind == "avoid_room" and spec.course == course:
                allowed = [s for s in allowed if s.room not in spec.rooms]
            if spec.kind == "only_rooms" and spec.course == course:
                allowed = [s for s in allowed if s.room in spec.rooms]
        cap = _gap_capacity(allowed)
        if count > cap:
            reasons.append(f"Course {course} has {count} students, but the gap rule allows at most {cap} of them "
                           f"in the rooms it may use.")
            fixes.append(f"Add a room for {course}, or relax a rule that limits where {course} can sit.")
    if not reasons and mode == "spread":
        reasons.append("The rooms cannot be filled evenly with these students and rules.")
        fixes.append("Switch from 'Spread evenly' to 'Use fewer rooms'.")
    if not reasons and ctx.rules and solver_status == "infeasible":
        for rule, spec in ctx.rules:
            others = [s for r2, s in ctx.rules if r2.id != rule.id]
            trial = solve(SolveRequest(seats=_seats_without_rule(ctx, spec), groups=ctx.groups(), rules=others,
                                       mode=mode, time_limit=5, seed=get_settings().solver_seed))
            if trial.ok:
                reasons.append(f"The confirmed rule \"{spec.describe()}\" makes a valid plan impossible.")
                fixes.append("Edit or remove that rule, or add another room.")
                break
    if not reasons:
        if solver_status == "unknown":
            reasons.append(f"The solver ran out of time ({get_settings().solver_time_limit_seconds:.0f} s) "
                           f"before it found a valid plan.")
            fixes.append("Add a room to give the solver more space, or try again.")
        else:
            reasons.append("These rooms cannot seat every student while keeping same-course students apart.")
            fixes.append("Add one more room, or reopen a closed room.")
    return {"reasons": reasons, "suggestions": fixes}


def _seats_without_rule(ctx: Context, spec: RuleSpec) -> list[Seat]:
    if spec.kind != "leave_row_empty":
        return ctx.seats
    empty = defaultdict(set)
    for s in ctx.specs:
        if s.kind == "leave_row_empty" and s is not spec:
            for rn in s.rooms:
                empty[rn].add(s.row)
    out = []
    for room in ctx.rooms:
        out.extend(room_seats(room, empty.get(room.name)))
    return out


# ---------------------------------------------------------------- saving

def log_change(session: Session, actor: str, role: str, action: str, what: str, why: str = "",
               plan_id: Optional[int] = None) -> None:
    entry = ChangeLog(actor=actor, actor_role=role, action=action, what=what, why=why, plan_id=plan_id)
    session.add(entry)
    session.commit()
    events.publish("changelog", {"action": action, "what": what, "actor": actor})


def next_version(session: Session, exam_date: str, exam_session: str) -> int:
    plans = session.exec(select(Plan).where(Plan.exam_date == exam_date, Plan.exam_session == exam_session)).all()
    return max([p.version for p in plans], default=0) + 1


def latest_active_plan(session: Session, exam_date: str, exam_session: str) -> Optional[Plan]:
    plans = session.exec(select(Plan).where(Plan.exam_date == exam_date, Plan.exam_session == exam_session,
                                            Plan.status.in_(ACTIVE_STATUSES))).all()
    return max(plans, key=lambda p: p.version, default=None)


def _save(session: Session, ctx: Context, placement: dict[str, tuple[str, int, int]], *, mode: str, actor: str,
          reason: str, parent: Optional[Plan], stats: dict) -> Plan:
    # Older unpublished versions are replaced by this one.
    for old in session.exec(select(Plan).where(Plan.exam_date == ctx.exam_date, Plan.exam_session == ctx.exam_session,
                                               Plan.status.in_(["draft", "pending_approval"]))).all():
        old.status = "superseded"
        session.add(old)
    plan = Plan(exam_date=ctx.exam_date, exam_session=ctx.exam_session,
                version=next_version(session, ctx.exam_date, ctx.exam_session), mode=mode,
                parent_plan_id=parent.id if parent else None, reason=reason, created_by=actor, stats=stats)
    session.add(plan)
    session.commit()
    session.refresh(plan)
    rows = []
    for reg_id, (room, row, col) in placement.items():
        reg = ctx.regs[reg_id]
        rows.append(SeatAssignment(plan_id=plan.id, registration_id=reg_id, roll_number=reg.roll_number,
                                   course_code=reg.course_code, accessible=bool(reg.needs_accessible_seat),
                                   room_name=room, row=row, col=col))
    session.add_all(rows)
    session.commit()
    result = verify_assignments(session, plan.exam_date, plan.exam_session, rows)
    plan.verifier = result
    plan.violation_count = result["violation_count"]
    per_room = Counter(r.room_name for r in rows)
    plan.stats = {**stats, "students": len(rows), "rooms_used": len(per_room),
                  "per_room": dict(sorted(per_room.items(), key=lambda kv: natural_key(kv[0])))}
    session.add(plan)
    session.commit()
    session.refresh(plan)
    events.publish("plan", {"plan_id": plan.id, "status": plan.status, "version": plan.version})
    return plan


def _clash_response(ctx: Context) -> dict:
    return {
        "ok": False,
        "kind": "clash",
        "explanation": {
            "reasons": [f"Roll {c['roll_number']} has two exams in this session: {', '.join(c['courses'])}."
                        for c in ctx.clashes],
            "suggestions": ["Cancel or move one of the clashing registrations in the portal, then generate again."],
        },
        "clashes": ctx.clashes,
    }


def generate(session: Session, exam_date: str, exam_session: str, mode: str, actor: str, role: str,
             reason: str = "Generated") -> dict:
    settings = get_settings()
    ctx = load_context(session, exam_date, exam_session)
    if ctx.clashes:
        result = _clash_response(ctx)
        log_change(session, actor, role, "plan.blocked", f"Plan for {exam_date} {exam_session} not generated: "
                   f"{len(ctx.clashes)} clash(es).", why=reason)
        return result
    if not ctx.regs:
        return {"ok": False, "kind": "empty", "explanation": {
            "reasons": ["There are no confirmed registrations for this date and session."],
            "suggestions": ["Import registrations first (Live transfer or upload)."]}}
    res = solve(SolveRequest(seats=ctx.seats, groups=ctx.groups(), rules=ctx.specs, mode=mode,
                             time_limit=settings.solver_time_limit_seconds, seed=settings.solver_seed))
    if not res.ok:
        explanation = explain_infeasible(ctx, mode, res.status)
        log_change(session, actor, role, "plan.failed", f"No valid plan for {exam_date} {exam_session}: "
                   + " ".join(explanation["reasons"]), why=reason)
        return {"ok": False, "kind": "infeasible", "solver_status": res.status, "solve_seconds": res.seconds,
                "explanation": explanation}
    placement = fill_students(res.seat_groups, ctx.students_by_group())
    plan = _save(session, ctx, placement, mode=mode, actor=actor, reason=reason,
                 parent=latest_active_plan(session, exam_date, exam_session),
                 stats={"solver_status": res.status, "solve_seconds": res.seconds, "mode": mode, "kind": "generate"})
    log_change(session, actor, role, "plan.generated",
               f"Plan v{plan.version} for {exam_date} {exam_session}: {plan.stats['students']} students in "
               f"{plan.stats['rooms_used']} rooms, {plan.violation_count} violations.", why=reason, plan_id=plan.id)
    return {"ok": True, "plan_id": plan.id, "version": plan.version, "violations": plan.violation_count,
            "stats": plan.stats}


def replan(session: Session, base: Plan, actor: str, role: str, reason: str, on_step=None,
           seed_offset: int = 0) -> dict:
    """Repair ``base`` after a change, moving as few students as possible."""
    settings = get_settings()
    step = on_step or (lambda *a, **k: None)
    ctx = load_context(session, base.exam_date, base.exam_session)
    if ctx.clashes:
        return _clash_response(ctx)
    old = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == base.id)).all()
    old_by_reg = {a.registration_id: a for a in old}
    valid_seats = {s.key for s in ctx.seats}

    tentative, affected = [], set()
    for reg_id, reg in ctx.regs.items():
        a = old_by_reg.get(reg_id)
        if a is None:
            affected.add(reg_id)  # late registration
            continue
        if (a.room_name, a.row, a.col) not in valid_seats or a.course_code != reg.course_code \
                or a.accessible != bool(reg.needs_accessible_seat):
            affected.add(reg_id)
            continue
        tentative.append(a)
    removed = [a.roll_number for r, a in old_by_reg.items() if r not in ctx.regs]
    # Any kept student involved in a rule violation is also affected.
    check = verify_assignments(session, ctx.exam_date, ctx.exam_session, tentative)
    roll_to_reg = {a.roll_number: a.registration_id for a in tentative}
    for v in check["violations"]:
        if v["rule"] in ("one_seat_each", "clash"):
            continue
        for roll in ([v["roll_number"]] if v.get("roll_number") else v.get("roll_numbers", [])):
            if roll in roll_to_reg:
                affected.add(roll_to_reg[roll])
    kept = {a.registration_id: (a.room_name, a.row, a.col) for a in tentative if a.registration_id not in affected}
    group_of = {rid: (r.course_code, bool(r.needs_accessible_seat)) for rid, r in ctx.regs.items()}
    fixed = {seat: group_of[rid] for rid, seat in kept.items()}
    step("analyse", f"{len(affected)} student(s) affected, {len(kept)} can stay, {len(removed)} removed.")

    previously_seated = {rid for rid in ctx.regs if rid in old_by_reg}
    common = dict(seats=ctx.seats, groups=ctx.groups(), rules=ctx.specs, mode="compact",
                  time_limit=settings.solver_time_limit_seconds, seed=settings.solver_seed + seed_offset)
    stage = 1
    step("stage1", "Trying to keep every unaffected student fixed and place only the affected ones.")
    res = solve(SolveRequest(**common, fixed=fixed))
    if not res.ok:
        stage = 2
        step("stage2", f"Stage 1 not possible ({res.status}). Allowing others to move while minimising moves.")
        prefer = {seat: group_of[rid] for rid, seat in kept.items()}
        res = solve(SolveRequest(**common, prefer=prefer))
    if not res.ok:
        explanation = explain_infeasible(ctx, "compact", res.status)
        step("explain", " ".join(explanation["reasons"]))
        return {"ok": False, "kind": "infeasible", "stage": 3, "solver_status": res.status,
                "explanation": explanation, "affected": len(affected)}

    previous = {rid: seat for rid, seat in kept.items()}
    placement = fill_students(res.seat_groups, ctx.students_by_group(), previous=previous)
    moved = sorted(ctx.regs[r].roll_number for r in previously_seated
                   if placement.get(r) != (old_by_reg[r].room_name, old_by_reg[r].row, old_by_reg[r].col))
    added = sorted(ctx.regs[r].roll_number for r in ctx.regs if r not in old_by_reg)
    not_moved = len(previously_seated) - len(moved)
    stats = {"kind": "replan", "stage": stage, "solver_status": res.status, "solve_seconds": res.seconds,
             "mode": "compact", "affected": len(affected), "moved": len(moved), "not_moved": not_moved,
             "added": len(added), "removed": len(removed), "moved_rolls": moved[:500], "added_rolls": added,
             "removed_rolls": removed}
    plan = _save(session, ctx, placement, mode="compact", actor=actor, reason=reason, parent=base, stats=stats)
    log_change(session, actor, role, "plan.replanned",
               f"Plan v{plan.version} from v{base.version}: {len(moved)} moved, {not_moved} not moved, "
               f"{len(added)} added, {len(removed)} removed, {plan.violation_count} violations (stage {stage}).",
               why=reason, plan_id=plan.id)
    return {"ok": True, "plan_id": plan.id, "version": plan.version, "stage": stage,
            "violations": plan.violation_count, "stats": plan.stats}


def plan_diff(session: Session, plan: Plan, other: Optional[Plan]) -> dict:
    if other is None:
        return {"against_version": None, "moved": [], "added": [], "removed": []}
    a = {s.registration_id: s for s in session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id))}
    b = {s.registration_id: s for s in session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == other.id))}
    moved = []
    for rid, s in a.items():
        o = b.get(rid)
        if o is not None and (o.room_name, o.row, o.col) != (s.room_name, s.row, s.col):
            moved.append({"roll_number": s.roll_number, "course_code": s.course_code,
                          "from": {"room": o.room_name, "row": o.row, "col": o.col},
                          "to": {"room": s.room_name, "row": s.row, "col": s.col}})
    added = sorted(a[r].roll_number for r in a if r not in b)
    removed = sorted(b[r].roll_number for r in b if r not in a)
    moved.sort(key=lambda m: natural_key(m["roll_number"]))
    return {"against_version": other.version, "against_plan_id": other.id, "moved": moved,
            "added": added, "removed": removed}
