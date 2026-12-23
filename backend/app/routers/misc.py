import asyncio
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlmodel import Session, func, select

from ..agent.llm import agent_status
from ..db import get_session
from ..models import ChangeLog, IngestEvent, Plan, Registration, Role, Rule, iso
from ..security import Principal, require
from ..services import events
from ..services.planner import latest_active_plan
from ..services.rooms import capacity_summary

router = APIRouter(prefix="/api", tags=["misc"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


@router.get("/changelog")
def changelog(limit: int = 200, _: Principal = require(*STAFF), session: Session = Depends(get_session)):
    rows = session.exec(select(ChangeLog).order_by(ChangeLog.id.desc()).limit(max(1, min(limit, 1000)))).all()
    return [{"id": r.id, "at": iso(r.at), "actor": r.actor, "actor_role": r.actor_role,
             "action": r.action, "what": r.what, "why": r.why, "plan_id": r.plan_id} for r in rows]


@router.get("/dashboard")
def dashboard(exam_date: str | None = None, exam_session: str | None = None, principal: Principal = require(*STAFF),
              session: Session = Depends(get_session)):
    if not exam_date or not exam_session:
        first = session.exec(select(Registration.exam_date, Registration.exam_session)
                             .where(Registration.status == "confirmed")
                             .order_by(Registration.exam_date, Registration.exam_session)).first()
        if first:
            exam_date, exam_session = first
    cap = capacity_summary(session, exam_date, exam_session)
    plan = latest_active_plan(session, exam_date, exam_session) if exam_date else None
    published = None
    if exam_date:
        published = session.exec(select(Plan).where(Plan.exam_date == exam_date, Plan.exam_session == exam_session,
                                                    Plan.status == "published")).first()
    attention = session.exec(select(func.count()).select_from(IngestEvent).where(
        IngestEvent.outcome == "invalid", IngestEvent.resolved == False)).one()  # noqa: E712
    pending_rules = session.exec(select(func.count()).select_from(Rule).where(Rule.status == "pending")).one()
    stale = False
    if plan is not None:
        seated = (plan.stats or {}).get("students", 0)
        stale = seated != cap["registered"]
        newer = session.exec(select(Registration).where(Registration.exam_date == exam_date,
                                                        Registration.exam_session == exam_session,
                                                        Registration.updated_at > plan.created_at)).first()
        stale = stale or newer is not None

    if cap["rooms"] == 0:
        action = {"text": "Add rooms and their capacities.", "to": "/rooms"}
    elif cap["registered"] == 0:
        action = {"text": "Bring in registrations from the portal (Live transfer) or upload a file.", "to": "/live"}
    elif cap["difference"] < 0:
        action = {"text": f"{-cap['difference']} seats short. Add a room or repair broken seats.", "to": "/rooms"}
    elif plan is None:
        action = {"text": "Generate the seating plan.", "to": "/plan"}
    elif plan.violation_count:
        action = {"text": f"The latest plan has {plan.violation_count} rule violation(s). Re-plan it.", "to": "/replan"}
    elif stale:
        action = {"text": "Registrations changed after the latest plan. Re-plan to include them.", "to": "/replan"}
    elif plan.status == "draft":
        action = {"text": "Review the draft plan and send it for approval.", "to": "/plan"}
    elif plan.status == "pending_approval":
        action = {"text": "Waiting for the controller to approve the plan.", "to": "/approval"}
    else:
        action = {"text": "The plan is published. Students can see their seats.", "to": "/plan"}
    if principal.role == Role.CONTROLLER and plan is not None and plan.status == "pending_approval":
        action = {"text": "A plan is waiting for your approval.", "to": "/approval"}

    return {
        "exam_date": exam_date, "exam_session": exam_session, "capacity": cap,
        "plan": None if plan is None else {"id": plan.id, "version": plan.version, "status": plan.status,
                                           "violations": plan.violation_count, "stale": stale,
                                           "rooms_used": (plan.stats or {}).get("rooms_used")},
        "published_version": published.version if published else None,
        "needs_attention": attention, "pending_rules": pending_rules, "next_action": action,
        "agent": agent_status(),
    }


@router.get("/events/poll")
def poll(after: int = -1, _: Principal = require(*STAFF)):
    """Fallback for SSE: messages after an id. after=-1 returns only the current position."""
    if after < 0:
        _, latest = events.since(10**12)
        return {"messages": [], "latest": latest}
    messages, latest = events.since(after)
    return {"messages": messages, "latest": latest}


@router.get("/events/stream")
async def stream(request: Request, _: Principal = require(*STAFF)):
    queue = events.subscribe()

    async def gen():
        try:
            yield "retry: 3000\n\n"
            yield f"event: hello\ndata: {json.dumps({'ok': True})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            events.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
