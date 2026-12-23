"""Student pages. The student's identity always comes from the session cookie."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlmodel import Session, select

from ..db import get_session
from ..models import Notice, Plan, Registration, Role, SeatAssignment, Student, iso
from ..security import Principal, require
from ..services.pdf import hall_ticket

router = APIRouter(prefix="/api/student", tags=["student"])


def _current_student(session: Session, principal: Principal) -> Student:
    """The logged-in student. Both the id and the roll number in the signed session must match."""
    student = session.get(Student, principal.id)
    if student is None or student.roll_number != principal.login:
        raise HTTPException(status_code=401, detail="Please log in again.")
    return student


def _seat_rows(session: Session, roll: str) -> list[dict]:
    regs = session.exec(select(Registration).where(Registration.roll_number == roll,
                                                   Registration.status == "confirmed")).all()
    out = []
    for reg in sorted(regs, key=lambda r: (r.exam_date, r.exam_session)):
        published = session.exec(select(Plan).where(Plan.exam_date == reg.exam_date,
                                                    Plan.exam_session == reg.exam_session,
                                                    Plan.status == "published")).first()
        item = {"registration_id": reg.registration_id, "course_code": reg.course_code,
                "course_name": reg.course_name, "exam_date": reg.exam_date, "exam_session": reg.exam_session,
                "published": False, "seat": None, "changed": False, "previous_seat": None}
        if published is not None:
            a = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == published.id,
                                                          SeatAssignment.registration_id == reg.registration_id)).first()
            if a is not None:
                item["published"] = True
                item["plan_version"] = published.version
                item["seat"] = {"room": a.room_name, "row": a.row, "seat": a.col}
                earlier = session.exec(select(Plan).where(
                    Plan.exam_date == reg.exam_date, Plan.exam_session == reg.exam_session,
                    Plan.status == "superseded", Plan.published_at.is_not(None))).all()
                if earlier:
                    last = max(earlier, key=lambda p: p.published_at)
                    b = session.exec(select(SeatAssignment).where(
                        SeatAssignment.plan_id == last.id,
                        SeatAssignment.registration_id == reg.registration_id)).first()
                    if b is not None and (b.room_name, b.row, b.col) != (a.room_name, a.row, a.col):
                        item["changed"] = True
                        item["previous_seat"] = {"room": b.room_name, "row": b.row, "seat": b.col}
        out.append(item)
    return out


@router.get("/me")
def my_seat(principal: Principal = require(Role.STUDENT), session: Session = Depends(get_session)):
    student = _current_student(session, principal)
    notices = session.exec(select(Notice).where(Notice.roll_number == student.roll_number)
                           .order_by(Notice.created_at.desc())).all()
    return {
        "roll_number": student.roll_number, "full_name": student.full_name, "branch": student.branch,
        "exams": _seat_rows(session, student.roll_number),
        "notices": [{"id": n.id, "kind": n.kind, "message": n.message, "created_at": iso(n.created_at)}
                    for n in notices[:20]],
    }


@router.get("/hall-ticket/{registration_id}")
def my_hall_ticket(registration_id: str, principal: Principal = require(Role.STUDENT),
                   session: Session = Depends(get_session)):
    student = _current_student(session, principal)
    reg = session.exec(select(Registration).where(Registration.registration_id == registration_id)).first()
    # A registration that belongs to someone else looks exactly like one that does not exist.
    if reg is None or reg.roll_number != student.roll_number:
        raise HTTPException(status_code=404, detail="Not found.")
    plan = session.exec(select(Plan).where(Plan.exam_date == reg.exam_date, Plan.exam_session == reg.exam_session,
                                           Plan.status == "published")).first()
    a = None
    if plan is not None:
        a = session.exec(select(SeatAssignment).where(SeatAssignment.plan_id == plan.id,
                                                      SeatAssignment.registration_id == reg.registration_id)).first()
    if a is None:
        raise HTTPException(status_code=409, detail="Your seat is not published yet.")
    return Response(hall_ticket(student, reg, a, plan), media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=hall_ticket_{student.roll_number}.pdf"})
