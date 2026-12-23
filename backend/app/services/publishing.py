"""Send for approval, approve, reject and emergency publish."""
from datetime import date

from fastapi import HTTPException
from sqlmodel import Session, select

from ..config import get_settings
from ..models import Notice, Plan, SeatAssignment, utcnow
from . import events
from .planner import log_change
from .verifier import verify_plan


def reverify(session: Session, plan: Plan) -> dict:
    result = verify_plan(session, plan)
    plan.verifier = result
    plan.violation_count = result["violation_count"]
    session.add(plan)
    session.commit()
    session.refresh(plan)
    return result


def _require_clean(session: Session, plan: Plan, action: str) -> dict:
    result = reverify(session, plan)
    if not result["ok"]:
        raise HTTPException(status_code=409, detail=f"Cannot {action}: the verifier found "
                                                    f"{result['violation_count']} rule violation(s).")
    return result


def submit(session: Session, plan: Plan, actor: str, role: str) -> Plan:
    if plan.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail=f"Plan is {plan.status}; only a draft can be sent for approval.")
    _require_clean(session, plan, "send for approval")
    plan.status = "pending_approval"
    session.add(plan)
    session.commit()
    log_change(session, actor, role, "plan.submitted", f"Plan v{plan.version} sent for approval.", plan_id=plan.id)
    events.publish("plan", {"plan_id": plan.id, "status": plan.status})
    return plan


def _publish(session: Session, plan: Plan, actor: str) -> int:
    previous = session.exec(select(Plan).where(Plan.exam_date == plan.exam_date, Plan.exam_session == plan.exam_session,
                                               Plan.status == "published", Plan.id != plan.id)).all()
    old_seats = {}
    for p in previous:
        for a in session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == p.id)).all():
            old_seats[a.registration_id] = (a.room_name, a.row, a.col)
        p.status = "superseded"
        session.add(p)
    plan.status = "published"
    plan.published_at = utcnow()
    plan.reviewed_by = plan.reviewed_by or actor
    session.add(plan)
    changed = 0
    for a in session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id)).all():
        before = old_seats.get(a.registration_id)
        seat = f"Room {a.room_name}, row {a.row}, seat {a.col}"
        if before is None:
            session.add(Notice(roll_number=a.roll_number, plan_id=plan.id, kind="published",
                               message=f"Your seat for {plan.exam_date} {plan.exam_session} is published: {seat}."))
        elif before != (a.room_name, a.row, a.col):
            changed += 1
            session.add(Notice(roll_number=a.roll_number, plan_id=plan.id, kind="seat_changed",
                               message=f"Your seat has changed. New seat: {seat} (was Room {before[0]}, "
                                       f"row {before[1]}, seat {before[2]})."))
    session.commit()
    events.publish("plan", {"plan_id": plan.id, "status": plan.status})
    return changed


def approve(session: Session, plan: Plan, actor: str, role: str, comment: str) -> Plan:
    if plan.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Plan is {plan.status}; only a plan waiting for approval "
                                                    f"can be approved.")
    _require_clean(session, plan, "approve")
    plan.reviewed_by = actor
    plan.reviewed_at = utcnow()
    plan.review_comment = comment
    changed = _publish(session, plan, actor)
    log_change(session, actor, role, "plan.approved",
               f"Plan v{plan.version} approved and published ({changed} student(s) notified of a seat change).",
               why=comment, plan_id=plan.id)
    return plan


def reject(session: Session, plan: Plan, actor: str, role: str, comment: str) -> Plan:
    if plan.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Plan is {plan.status}; only a plan waiting for approval "
                                                    f"can be rejected.")
    if not comment.strip():
        raise HTTPException(status_code=422, detail="Please give a reason for rejecting.")
    plan.status = "rejected"
    plan.reviewed_by = actor
    plan.reviewed_at = utcnow()
    plan.review_comment = comment
    session.add(plan)
    session.commit()
    log_change(session, actor, role, "plan.rejected", f"Plan v{plan.version} rejected.", why=comment, plan_id=plan.id)
    events.publish("plan", {"plan_id": plan.id, "status": plan.status})
    return plan


def emergency_publish(session: Session, plan: Plan, actor: str, role: str, reason: str) -> Plan:
    if not reason.strip():
        raise HTTPException(status_code=422, detail="A reason is required for an emergency publish.")
    if plan.status not in ("draft", "pending_approval", "rejected"):
        raise HTTPException(status_code=409, detail=f"Plan is {plan.status} and cannot be published.")
    if not get_settings().demo_allow_emergency_any_day and plan.exam_date != date.today().isoformat():
        raise HTTPException(status_code=409, detail="Emergency publish is only allowed on the exam day.")
    _require_clean(session, plan, "publish")
    plan.emergency = True
    plan.emergency_reason = reason
    plan.reviewed_at = utcnow()
    changed = _publish(session, plan, actor)
    log_change(session, actor, role, "plan.emergency_published",
               f"Plan v{plan.version} published in an emergency ({changed} seat change notice(s)).",
               why=reason, plan_id=plan.id)
    return plan
