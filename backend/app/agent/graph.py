"""Re-plan agent (LangGraph).

understand -> [pause: staff confirm] -> apply -> replan -> verify -> retry | explain -> await_approval

The model only produces a structured change. Code validates and applies it,
the CP-SAT solver assigns seats, the verifier checks, and a human approves.
"""
import threading
import time
from typing import Any, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from sqlmodel import Session, select

from ..db import get_engine
from ..models import AgentRun, Registration, Role, Room, Rule, iso, utcnow
from ..rules_schema import RuleSpec
from ..services import events, publishing
from ..services.planner import generate, latest_active_plan, log_change, replan
from ..services.rooms import find_room, list_rooms
from ..services.seats import suggest_grid
from ..services.verifier import verify_plan
from .llm import understand_change
from .schemas import UnderstoodChange

MAX_ATTEMPTS = 2


class AgentState(TypedDict, total=False):
    run_id: int
    actor: str
    role: str
    text: str
    exam_date: str
    exam_session: str
    change: dict
    question: Optional[str]
    offline: bool
    attempts: int
    plan_id: Optional[int]
    outcome: dict
    verified: bool


def _step(run_id: int, name: str, message: str, status: str = "done", data: Optional[dict] = None) -> None:
    with Session(get_engine()) as s:
        run = s.get(AgentRun, run_id)
        if run is None:
            return
        entry = {"step": name, "status": status, "message": message, "at": iso(utcnow())}
        if data:
            entry["data"] = data
        run.steps = [*(run.steps or []), entry]
        s.add(run)
        s.commit()
    events.publish("agent", {"run_id": run_id, **entry})


def _set_run(run_id: int, **fields: Any) -> None:
    with Session(get_engine()) as s:
        run = s.get(AgentRun, run_id)
        for k, v in fields.items():
            setattr(run, k, v)
        s.add(run)
        s.commit()
    events.publish("agent", {"run_id": run_id, "step": "status", "status": fields.get("status", ""), "message": ""})


# ------------------------------------------------------------------ validation

def validate_change(session: Session, change: UnderstoodChange, mapping: dict[str, str], exam_date: str,
                    exam_session: str) -> tuple[Optional[dict], Optional[str]]:
    """Check the model's change against real data. Returns (change, question)."""
    rooms = {r.name: r for r in list_rooms(session)}
    if change.action == "unclear":
        return None, change.question or "Please describe the change more precisely."

    def known_room(name: Optional[str]) -> tuple[Optional[Room], Optional[str]]:
        if not name:
            return None, f"Which room? Rooms: {', '.join(rooms) or 'none yet'}."
        room = find_room(session, name)
        if room is None:
            return None, f"There is no room called \"{name}\". Which room did you mean? Rooms: {', '.join(rooms)}."
        return room, None

    out: dict = {"action": change.action, "summary": change.summary}
    if change.action in ("close_room", "reopen_room", "mark_seats_broken"):
        room, q = known_room(change.room)
        if q:
            return None, q
        out["room"] = room.name
        if change.action == "close_room" and room.closed:
            return None, f"Room {room.name} is already closed. Did you mean another room?"
        if change.action == "reopen_room" and not room.closed:
            return None, f"Room {room.name} is already open. Did you mean another room?"
        if change.action == "mark_seats_broken":
            if not change.seats:
                return None, f"Which seats in Room {room.name}? Give row and seat, e.g. \"row 2 seat 5\"."
            bad = [f"row {s.row} seat {s.seat}" for s in change.seats
                   if not (1 <= s.row <= room.rows and 1 <= s.seat <= room.cols)]
            if bad:
                return None, f"Room {room.name} has {room.rows} rows of {room.cols} seats; " \
                             f"{', '.join(bad)} does not exist. Which seats did you mean?"
            out["seats"] = [[s.row, s.seat] for s in change.seats]
        out["summary"] = {"close_room": f"Close Room {room.name} and move its students.",
                          "reopen_room": f"Reopen Room {room.name}.",
                          "mark_seats_broken": f"Mark {len(change.seats)} seat(s) in Room {room.name} as broken: "
                                               + ", ".join(f"row {s.row} seat {s.seat}" for s in change.seats) + "."
                          }[change.action]
        return out, None
    if change.action == "add_room":
        if not change.room:
            return None, "What is the new room called?"
        if find_room(session, change.room) is not None:
            return None, f"Room {change.room} already exists. Did you mean to reopen it?"
        if not change.capacity or change.capacity < 1:
            return None, f"How many seats does Room {change.room} have?"
        rows, cols = suggest_grid(change.capacity)
        out.update(room=change.room.strip(), capacity=int(change.capacity), rows=rows, cols=cols,
                   ground_floor=bool(change.ground_floor))
        out["summary"] = f"Add Room {out['room']} with {out['capacity']} seats ({rows} x {cols})" + \
                         (" on the ground floor." if out["ground_floor"] else ".")
        return out, None
    if change.action in ("add_late_registration", "cancel_registration"):
        roll = mapping.get(change.student_ref or "", None)
        if change.action == "cancel_registration" and not roll:
            return None, "Whose registration should be cancelled? Give the roll number."
        if roll:
            reg = session.exec(select(Registration).where(
                Registration.roll_number == roll.upper(), Registration.exam_date == exam_date,
                Registration.exam_session == exam_session)).first()
            if reg is None:
                return None, f"No registration for {roll.upper()} on {exam_date} {exam_session}. Check the roll number."
            if change.action == "cancel_registration" and reg.status == "cancelled":
                return None, f"{roll.upper()} is already cancelled."
            if change.action == "add_late_registration" and reg.status != "confirmed":
                return None, f"{roll.upper()}'s registration is not confirmed."
            out["roll_number"] = reg.roll_number
            out["registration_id"] = reg.registration_id
        out["summary"] = (f"Cancel the registration of {out['roll_number']} and free the seat."
                          if change.action == "cancel_registration" else
                          f"Seat the late registration of {out['roll_number']}." if roll else
                          "Seat every confirmed registration that has no seat yet.")
        return out, None
    if change.action == "add_rule":
        try:
            spec = RuleSpec(kind=change.rule_kind, course=change.rule_course, courses=change.rule_courses,
                            rooms=change.rule_rooms, row=change.rule_row, max_students=change.rule_max_students)
        except Exception as exc:  # noqa: BLE001 - surfaced to staff as a question
            return None, f"I could not turn that into a rule ({exc}). Please rephrase it."
        for rn in spec.rooms:
            if find_room(session, rn) is None:
                return None, f"There is no room called \"{rn}\". Which room did you mean?"
        out["rule"] = spec.model_dump()
        out["summary"] = f"Add the rule: {spec.describe()}"
        return out, None
    return None, "Please describe the change more precisely."


# ------------------------------------------------------------------ nodes

def node_understand(state: AgentState) -> AgentState:
    run_id = state["run_id"]
    _step(run_id, "understand", "Understanding the change…", status="running")
    with Session(get_engine()) as s:
        rooms = [r.name for r in list_rooms(s)]
        regs = s.exec(select(Registration)).all()
        courses = sorted({r.course_code for r in regs})
        names = list({r.full_name for r in regs})
        change, mapping, offline, note = understand_change(state["text"], rooms, courses, names)
        validated, question = validate_change(s, change, mapping, state["exam_date"], state["exam_session"])
    if question:
        _step(run_id, "understand", f"Question: {question}", status="question")
        _set_run(run_id, status="needs_clarification", question=question, offline=offline)
        return {"question": question, "offline": offline}
    msg = f"Understood: {validated['summary']}" + (" (offline mode)" if offline else "")
    if note:
        msg += f" {note}"
    _step(run_id, "understand", msg, data={"change": validated})
    _step(run_id, "confirm", "Waiting for staff to confirm.", status="waiting")
    _set_run(run_id, status="awaiting_confirmation", change=validated, offline=offline)
    return {"change": validated, "offline": offline, "question": None}


def node_apply(state: AgentState) -> AgentState:
    run_id, ch = state["run_id"], state["change"]
    _step(run_id, "confirm", "Confirmed by staff.")
    _set_run(run_id, status="running")
    with Session(get_engine()) as s:
        action = ch["action"]
        if action in ("close_room", "reopen_room", "mark_seats_broken"):
            room = find_room(s, ch["room"])
            if action == "close_room":
                room.closed = True
            elif action == "reopen_room":
                room.closed = False
            else:
                broken = [list(map(int, b)) for b in (room.broken_seats or [])]
                for seat in ch["seats"]:
                    if seat not in broken:
                        broken.append(seat)
                room.broken_seats = broken
            s.add(room)
        elif action == "add_room":
            s.add(Room(name=ch["room"], capacity=ch["capacity"], rows=ch["rows"], cols=ch["cols"],
                       ground_floor=ch["ground_floor"]))
        elif action == "cancel_registration":
            reg = s.exec(select(Registration).where(Registration.registration_id == ch["registration_id"])).first()
            reg.status = "cancelled"
            reg.source = "agent"
            reg.updated_at = utcnow()
            s.add(reg)
        elif action == "add_rule":
            spec = RuleSpec.model_validate(ch["rule"])
            s.add(Rule(text=state["text"], spec=spec.model_dump(), status="confirmed", created_by=state["actor"],
                       understood_by="offline" if state.get("offline") else "agent", confirmed_at=utcnow()))
        s.commit()
        log_change(s, state["actor"], state["role"], f"agent.{action}", ch["summary"], why=state["text"])
    _step(run_id, "apply", f"Applied: {ch['summary']}")
    return {"attempts": 0}


def node_replan(state: AgentState) -> AgentState:
    run_id = state["run_id"]
    attempt = state.get("attempts", 0)
    _step(run_id, "replan", "Re-planning with the solver…" if attempt == 0 else
          f"Retrying the solver (attempt {attempt + 1})…", status="running")
    with Session(get_engine()) as s:
        base = latest_active_plan(s, state["exam_date"], state["exam_session"])
        if base is None:
            out = generate(s, state["exam_date"], state["exam_session"], "compact", state["actor"], state["role"],
                           reason=state["text"])
        else:
            out = replan(s, base, state["actor"], state["role"], state["text"], seed_offset=attempt,
                         on_step=lambda name, msg: _step(run_id, name, msg))
    if out.get("ok"):
        st = out.get("stats", {})
        if st.get("kind") == "replan":
            msg = (f"Plan v{out['version']} ready (stage {out['stage']}): {st['moved']} moved, {st['not_moved']} "
                   f"not moved, {st['added']} added, {st['removed']} removed, solved in {st['solve_seconds']} s.")
        else:
            msg = f"Plan v{out['version']} generated: {st.get('students')} students in {st.get('rooms_used')} rooms."
        _step(run_id, "replan", msg, data={"plan_id": out["plan_id"]})
        return {"plan_id": out["plan_id"], "outcome": out, "attempts": attempt + 1}
    return {"plan_id": None, "outcome": out, "attempts": MAX_ATTEMPTS}


def node_verify(state: AgentState) -> AgentState:
    run_id = state["run_id"]
    if not state.get("plan_id"):
        return {"verified": False}
    with Session(get_engine()) as s:
        from ..models import Plan
        plan = s.get(Plan, state["plan_id"])
        result = verify_plan(s, plan)
        plan.verifier = result
        plan.violation_count = result["violation_count"]
        s.add(plan)
        s.commit()
    if result["ok"]:
        _step(run_id, "verify", f"Verifier: 0 violations ({result['checked']['students_seated']} students checked).")
    else:
        _step(run_id, "verify", f"Verifier found {result['violation_count']} violation(s).", status="failed")
    return {"verified": result["ok"]}


def route_after_verify(state: AgentState) -> str:
    if state.get("verified"):
        return "await_approval"
    if state.get("plan_id") and state.get("attempts", 0) < MAX_ATTEMPTS:
        return "replan"
    return "explain"


def node_explain(state: AgentState) -> AgentState:
    run_id = state["run_id"]
    out = state.get("outcome") or {}
    exp = out.get("explanation") or {"reasons": ["The plan did not pass the verifier."],
                                     "suggestions": ["Check the rules and rooms, then try again."]}
    _step(run_id, "explain", " ".join(exp["reasons"]) + " Suggested: " + " ".join(exp["suggestions"]), status="failed")
    _set_run(run_id, status="failed", result={"ok": False, "explanation": exp})
    return {}


def node_await_approval(state: AgentState) -> AgentState:
    run_id = state["run_id"]
    with Session(get_engine()) as s:
        from ..models import Plan
        plan = s.get(Plan, state["plan_id"])
        publishing.submit(s, plan, state["actor"], state["role"])
        stats = plan.stats
    _step(run_id, "await_approval", "Sent to the controller for approval. Students are notified only after approval.")
    _set_run(run_id, status="done", plan_id=state["plan_id"], result={"ok": True, "plan_id": state["plan_id"],
                                                                        "stats": stats})
    return {}


def _build():
    g = StateGraph(AgentState)
    g.add_node("understand", node_understand)
    g.add_node("apply", node_apply)
    g.add_node("replan", node_replan)
    g.add_node("verify", node_verify)
    g.add_node("explain", node_explain)
    g.add_node("await_approval", node_await_approval)
    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", lambda s: END if s.get("question") else "apply")
    g.add_edge("apply", "replan")
    g.add_edge("replan", "verify")
    g.add_conditional_edges("verify", route_after_verify)
    g.add_edge("explain", END)
    g.add_edge("await_approval", END)
    return g.compile(checkpointer=MemorySaver(), interrupt_before=["apply"])


GRAPH = _build()
_running: set[int] = set()
_lock = threading.Lock()


def _config(run_id: int) -> dict:
    return {"configurable": {"thread_id": f"run-{run_id}"}}


def start_run(run_id: int, actor: str, role: str) -> None:
    with Session(get_engine()) as s:
        run = s.get(AgentRun, run_id)
        state: AgentState = {"run_id": run_id, "actor": actor, "role": role, "text": run.text,
                             "exam_date": run.exam_date, "exam_session": run.exam_session}
    try:
        GRAPH.invoke(state, _config(run_id))
    except Exception as exc:  # noqa: BLE001 - shown to staff, never hidden
        _step(run_id, "error", f"Agent error: {exc.__class__.__name__}: {exc}", status="failed")
        _set_run(run_id, status="failed", result={"ok": False, "error": str(exc)})


def resume_run(run_id: int) -> None:
    with _lock:
        if run_id in _running:
            return
        _running.add(run_id)
    try:
        GRAPH.invoke(None, _config(run_id))
    except Exception as exc:  # noqa: BLE001
        _step(run_id, "error", f"Agent error: {exc.__class__.__name__}: {exc}", status="failed")
        _set_run(run_id, status="failed", result={"ok": False, "error": str(exc)})
    finally:
        with _lock:
            _running.discard(run_id)


def is_paused(run_id: int) -> bool:
    snap = GRAPH.get_state(_config(run_id))
    return bool(snap and snap.next and "apply" in snap.next)


def resume_in_background(run_id: int) -> None:
    threading.Thread(target=resume_run, args=(run_id,), daemon=True).start()


def wait_until_finished(run_id: int, timeout: float = 120) -> None:
    end = time.time() + timeout
    while time.time() < end:
        with _lock:
            if run_id not in _running:
                return
        time.sleep(0.1)
