import threading
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select

from ..config import get_settings
from ..db import get_session
from ..models import Role, StaffUser, Student, utcnow
from ..security import Principal, current_principal, end_session, require, start_session, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

HOME = {Role.STUDENT: "/my-seat", Role.EXAMCELL: "/dashboard", Role.CONTROLLER: "/approval"}


# Staff lockout, kept in memory: 5 failed tries lock an email for 5 minutes.
_staff_failures: dict[str, tuple[int, object]] = {}
_staff_lock = threading.Lock()


class StaffLogin(BaseModel):
    email: str
    password: str


class StudentLogin(BaseModel):
    roll_number: str
    date_of_birth: str


def _me(payload: dict) -> dict:
    return {"role": payload["role"], "name": payload["name"], "login": payload["login"],
            "home": HOME[payload["role"]]}


@router.post("/staff/login")
def staff_login(body: StaffLogin, response: Response, session: Session = Depends(get_session)):
    settings = get_settings()
    email = body.email.strip().lower()
    now = utcnow()
    with _staff_lock:
        count, locked_until = _staff_failures.get(email, (0, None))
    if locked_until and locked_until > now:
        minutes = max(1, int((locked_until - now).total_seconds() // 60) + 1)
        raise HTTPException(status_code=423, detail=f"Too many failed tries. Try again in {minutes} minute(s).")
    user = session.exec(select(StaffUser).where(StaffUser.email == email)).first()
    if user is None or not verify_password(user.password_hash, body.password):
        count += 1
        with _staff_lock:
            if count >= settings.student_lock_attempts:
                _staff_failures[email] = (0, now + timedelta(minutes=settings.student_lock_minutes))
            else:
                _staff_failures[email] = (count, None)
        raise HTTPException(status_code=401, detail="Email or password is not correct.")
    with _staff_lock:
        _staff_failures.pop(email, None)
    payload = start_session(response, kind="staff", id=user.id, role=user.role, name=user.full_name, login=user.email)
    return _me(payload)


@router.post("/student/login")
def student_login(body: StudentLogin, response: Response, session: Session = Depends(get_session)):
    settings = get_settings()
    roll = body.roll_number.strip().upper()
    student = session.exec(select(Student).where(Student.roll_number == roll)).first()
    now = utcnow()
    if student is not None and student.locked_until and student.locked_until > now:
        minutes = max(1, int((student.locked_until - now).total_seconds() // 60) + 1)
        raise HTTPException(status_code=423, detail=f"Too many failed tries. Try again in {minutes} minute(s).")
    if student is None or student.date_of_birth != body.date_of_birth.strip():
        if student is not None:
            student.failed_attempts += 1
            if student.failed_attempts >= settings.student_lock_attempts:
                student.locked_until = now + timedelta(minutes=settings.student_lock_minutes)
                student.failed_attempts = 0
            session.add(student)
            session.commit()
        raise HTTPException(status_code=401, detail="Roll number or date of birth is not correct.")
    student.failed_attempts = 0
    student.locked_until = None
    session.add(student)
    session.commit()
    payload = start_session(response, kind="student", id=student.id, role=Role.STUDENT, name=student.full_name,
                            login=student.roll_number)
    return _me(payload)


@router.post("/logout")
def logout(response: Response, _: Principal = require(Role.STUDENT, Role.EXAMCELL, Role.CONTROLLER)):
    end_session(response)
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    p = current_principal(request)
    return {"role": p.role, "name": p.name, "login": p.login, "home": HOME[p.role]}
