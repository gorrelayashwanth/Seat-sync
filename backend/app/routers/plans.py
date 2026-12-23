from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..db import get_session
from ..models import Plan, Registration, Role, SeatAssignment, iso
from ..security import Principal, require
from ..services import publishing
from ..services.pdf import room_charts
from ..services.planner import generate, plan_diff
from ..services.rooms import empty_rows_by_room, list_rooms, room_to_dict
from ..services.seats import natural_key

router = APIRouter(prefix="/api/plans", tags=["plans"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


class GenerateIn(BaseModel):
    exam_date: str
    exam_session: str = Field(pattern="^(FN|AN)$")
    mode: str = Field(default="compact", pattern="^(compact|spread)$")


class CommentIn(BaseModel):
    comment: str = ""


class ReasonIn(BaseModel):
    reason: str = ""


def plan_summary(p: Plan) -> dict:
    return {"id": p.id, "exam_date": p.exam_date, "exam_session": p.exam_session, "version": p.version,
            "status": p.status, "mode": p.mode, "parent_plan_id": p.parent_plan_id, "reason": p.reason,
            "created_by": p.created_by, "created_at": iso(p.created_at),
            "violation_count": p.violation_count, "stats": {k: v for k, v in (p.stats or {}).items()
                                                             if k not in ("moved_rolls",)},
            "reviewed_by": p.reviewed_by, "review_comment": p.review_comment,
            "reviewed_at": iso(p.reviewed_at) if p.reviewed_at else None,
            "emergency": p.emergency, "emergency_reason": p.emergency_reason,
            "published_at": iso(p.published_at) if p.published_at else None}


def _get(session: Session, plan_id: int) -> Plan:
    plan = session.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found.")
    return plan


@router.post("/generate")
def generate_plan(body: GenerateIn, principal: Principal = require(Role.EXAMCELL),
                  session: Session = Depends(get_session)):
    reason = "Generated (spread evenly)" if body.mode == "spread" else "Generated (use fewer rooms)"
    return generate(session, body.exam_date, body.exam_session, body.mode, principal.login, principal.role, reason)


@router.get("")
def list_plans(exam_date: str | None = None, exam_session: str | None = None, _: Principal = require(*STAFF),
               session: Session = Depends(get_session)):
    stmt = select(Plan)
    if exam_date:
        stmt = stmt.where(Plan.exam_date == exam_date)
    if exam_session:
        stmt = stmt.where(Plan.exam_session == exam_session)
    plans = sorted(session.exec(stmt).all(), key=lambda p: (p.exam_date, p.exam_session, -p.version))
    return [plan_summary(p) for p in plans]


@router.get("/{plan_id}")
def plan_detail(plan_id: int, _: Principal = require(*STAFF), session: Session = Depends(get_session)):
    plan = _get(session, plan_id)
    assignments = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id)).all()
    regs = {r.registration_id: r for r in session.exec(select(Registration).where(
        Registration.exam_date == plan.exam_date, Registration.exam_session == plan.exam_session)).all()}
    empty = empty_rows_by_room(session)
    used_rooms = {a.room_name for a in assignments}
    rooms = [room_to_dict(r, empty.get(r.name)) for r in list_rooms(session)]
    for r in rooms:
        r["empty_rows"] = sorted(empty.get(r["name"], set()))
        r["used"] = r["name"] in used_rooms
    parent = session.get(Plan, plan.parent_plan_id) if plan.parent_plan_id else None
    published = session.exec(select(Plan).where(Plan.exam_date == plan.exam_date, Plan.exam_session == plan.exam_session,
                                                Plan.status == "published", Plan.id != plan.id)).first()
    courses = sorted({a.course_code for a in assignments})
    course_names = {}
    for r in regs.values():
        course_names.setdefault(r.course_code, r.course_name)
    return {
        "plan": plan_summary(plan),
        "verifier": plan.verifier,
        "rooms": rooms,
        "courses": [{"code": c, "name": course_names.get(c, c)} for c in courses],
        "assignments": [{"registration_id": a.registration_id, "roll_number": a.roll_number,
                         "full_name": regs[a.registration_id].full_name if a.registration_id in regs else "",
                         "course_code": a.course_code, "accessible": a.accessible, "room": a.room_name,
                         "row": a.row, "col": a.col}
                        for a in sorted(assignments, key=lambda a: (natural_key(a.room_name), a.row, a.col))],
        "diff_parent": plan_diff(session, plan, parent),
        "diff_published": plan_diff(session, plan, published) if published else None,
    }


@router.post("/{plan_id}/verify")
def verify(plan_id: int, _: Principal = require(*STAFF), session: Session = Depends(get_session)):
    return publishing.reverify(session, _get(session, plan_id))


@router.post("/{plan_id}/submit")
def submit(plan_id: int, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    return plan_summary(publishing.submit(session, _get(session, plan_id), principal.login, principal.role))


@router.post("/{plan_id}/approve")
def approve(plan_id: int, body: CommentIn, principal: Principal = require(Role.CONTROLLER),
            session: Session = Depends(get_session)):
    return plan_summary(publishing.approve(session, _get(session, plan_id), principal.login, principal.role,
                                           body.comment))


@router.post("/{plan_id}/reject")
def reject(plan_id: int, body: CommentIn, principal: Principal = require(Role.CONTROLLER),
           session: Session = Depends(get_session)):
    return plan_summary(publishing.reject(session, _get(session, plan_id), principal.login, principal.role,
                                          body.comment))


@router.post("/{plan_id}/emergency-publish")
def emergency(plan_id: int, body: ReasonIn, principal: Principal = require(Role.EXAMCELL, Role.CONTROLLER),
              session: Session = Depends(get_session)):
    reason = body.reason.strip()
    if principal.role == Role.CONTROLLER and not reason:
        reason = "Published by the controller on exam day."
    return plan_summary(publishing.emergency_publish(session, _get(session, plan_id), principal.login,
                                                     principal.role, reason))


@router.get("/{plan_id}/pdf")
def plan_pdf(plan_id: int, room: str | None = None, _: Principal = require(*STAFF),
             session: Session = Depends(get_session)):
    plan = _get(session, plan_id)
    rooms = list_rooms(session)
    if room:
        rooms = [r for r in rooms if r.name == room]
        if not rooms:
            raise HTTPException(status_code=404, detail="Room not found.")
    assignments = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id)).all()
    used = {a.room_name for a in assignments}
    rooms = [r for r in rooms if r.name in used]
    pdf = room_charts(plan, rooms, list(assignments), "Room chart")
    name = f"seatsync_plan_v{plan.version}_{plan.exam_date}_{plan.exam_session}{'_' + room if room else ''}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={name}"})
