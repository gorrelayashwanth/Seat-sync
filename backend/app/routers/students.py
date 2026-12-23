from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from ..db import get_session
from ..models import Registration, Role
from ..security import Principal, require
from ..services.seats import natural_key

router = APIRouter(prefix="/api", tags=["students"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


@router.get("/students")
def list_students(exam_date: str | None = None, exam_session: str | None = None, q: str | None = None,
                  _: Principal = require(*STAFF), session: Session = Depends(get_session)):
    stmt = select(Registration)
    if exam_date:
        stmt = stmt.where(Registration.exam_date == exam_date)
    if exam_session:
        stmt = stmt.where(Registration.exam_session == exam_session)
    rows = session.exec(stmt).all()
    if q:
        needle = q.strip().lower()
        rows = [r for r in rows if needle in r.roll_number.lower() or needle in r.full_name.lower()
                or needle in r.course_code.lower()]
    rows.sort(key=lambda r: natural_key(r.roll_number))
    return [{
        "registration_id": r.registration_id, "version": r.version, "roll_number": r.roll_number,
        "full_name": r.full_name, "branch": r.branch, "course_code": r.course_code, "course_name": r.course_name,
        "exam_date": r.exam_date, "exam_session": r.exam_session, "needs_accessible_seat": r.needs_accessible_seat,
        "status": r.status, "source": r.source,
    } for r in rows]


@router.get("/sessions")
def exam_sessions(_: Principal = require(*STAFF), session: Session = Depends(get_session)):
    rows = session.exec(select(Registration.exam_date, Registration.exam_session, Registration.status)).all()
    counts: dict[tuple[str, str], int] = {}
    for d, s, status in rows:
        if status == "confirmed":
            counts[(d, s)] = counts.get((d, s), 0) + 1
        else:
            counts.setdefault((d, s), 0)
    return [{"exam_date": d, "exam_session": s, "confirmed": n}
            for (d, s), n in sorted(counts.items(), key=lambda kv: (kv[0][0], kv[0][1] != "FN"))]
