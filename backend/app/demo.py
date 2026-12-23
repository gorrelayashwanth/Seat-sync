"""Synthetic demo data: invented names and example.com emails only."""
import random
from datetime import date, timedelta

from sqlmodel import Session, SQLModel, select

from .config import get_settings
from .db import get_engine
from .models import Room, Role, StaffUser
from .security import hash_password

DEMO_EXAM_DATE = "2027-04-17"
DEMO_SESSION = "FN"

COURSES = [
    # course_code, course_name, branch, roll prefix
    ("NOC-CS01", "Programming in Java", "CSE", "CS"),
    ("NOC-IT01", "Database Management Systems", "IT", "IT"),
    ("NOC-AD01", "Introduction to Machine Learning", "AIDS", "AD"),
    ("NOC-EC01", "Digital Circuits", "ECE", "EC"),
    ("NOC-ME01", "Engineering Mechanics", "MECH", "ME"),
]
ACCESSIBLE_ROLLS = {"CS007", "EC012", "ME021"}

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Isha", "Vihaan", "Anaya", "Arjun", "Saanvi", "Reyansh",
         "Tara", "Dhruv", "Kiara", "Advik", "Myra", "Nikhil", "Zoya", "Pranav", "Riya", "Yuvan", "Navya",
         "Ishaan", "Avni", "Kian", "Sara", "Laksh", "Mahi", "Veer", "Nila"]
LAST = ["Arora", "Bhat", "Chandran", "Desai", "Elango", "Fernandes", "Ghosh", "Hegde", "Iyer", "Joshi",
        "Kamath", "Lal", "Menon", "Nair", "Oberoi", "Pillai", "Rao", "Sethi", "Thakur", "Upadhyay", "Varghese",
        "Wadia", "Yadav", "Zaveri"]


def demo_registrations(per_course: int = 30, exam_date: str = DEMO_EXAM_DATE, session: str = DEMO_SESSION) -> list[dict]:
    rng = random.Random(20270417)
    out = []
    n = 0
    for code, name, branch, prefix in COURSES:
        for i in range(1, per_course + 1):
            n += 1
            roll = f"{prefix}{i:03d}"
            dob = date(2005, 1, 1) + timedelta(days=rng.randint(0, 700))
            out.append({
                "registration_id": f"REG{n:06d}",
                "version": 1,
                "roll_number": roll,
                "full_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                "email": f"{roll.lower()}@example.com",
                "date_of_birth": dob.isoformat(),
                "branch": branch,
                "course_code": code,
                "course_name": name,
                "exam_date": exam_date,
                "exam_session": session,
                "needs_accessible_seat": roll in ACCESSIBLE_ROLLS,
                "status": "confirmed",
            })
    return out


def seed_staff(session: Session) -> None:
    s = get_settings()
    for email, password, role, name in (
        (s.examcell_email, s.examcell_password, Role.EXAMCELL, "Exam Cell"),
        (s.controller_email, s.controller_password, Role.CONTROLLER, "Controller of Examinations"),
    ):
        user = session.exec(select(StaffUser).where(StaffUser.email == email)).first()
        if user is None:
            session.add(StaffUser(email=email, full_name=name, role=role, password_hash=hash_password(password)))
        else:
            user.password_hash = hash_password(password)
            user.role = role
            session.add(user)
    session.commit()


def seed_rooms(session: Session) -> None:
    for name in ("201", "202", "203", "204", "205"):
        if session.exec(select(Room).where(Room.name == name)).first() is None:
            session.add(Room(name=name, capacity=40, rows=5, cols=8, ground_floor=name in ("201", "202")))
    session.commit()


def reset_demo(with_registrations: bool = False) -> dict:
    """Drop every table, recreate it and load the demo staff and rooms."""
    from . import models  # noqa: F401
    from .services.ingest import apply_registration
    from .services.validation import RegistrationData

    engine = get_engine()
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_staff(session)
        seed_rooms(session)
        loaded = 0
        if with_registrations:
            for raw in demo_registrations():
                apply_registration(session, RegistrationData.model_validate(raw), source="seed")
                loaded += 1
            session.commit()
    return {"registrations": loaded, "rooms": 5}
