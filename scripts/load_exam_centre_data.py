"""Load the repo's exam-centre dataset (exam-centre-synthetic-data/) into SeatSync.

    python scripts/load_exam_centre_data.py            # reset, 15 rooms, 600 students via signed webhooks
    python scripts/load_exam_centre_data.py --direct   # write straight to the database (no server needed)
    python scripts/load_exam_centre_data.py --check-original   # also verify the dataset's own seating

The dataset has no email, date of birth or exam date, so this script fills them:
  email          <roll number>@example.com
  date_of_birth  a fixed synthetic date per roll number (written to sample_data/exam_centre_logins.csv)
  exam_date      --exam-date (default 2027-04-17); "Shift 1 - Morning" becomes session FN
All values stay synthetic.
"""
import argparse
import csv
import hashlib
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone

import _paths  # noqa: F401

import httpx  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.demo import reset_demo  # noqa: E402
from app.models import Room, SeatAssignment  # noqa: E402
from app.services.ingest import apply_registration  # noqa: E402
from app.services.signing import sign  # noqa: E402
from app.services.validation import RegistrationData, validate_registration  # noqa: E402
from app.services.verifier import verify_assignments  # noqa: E402

DATA = _paths.ROOT / "exam-centre-synthetic-data"
SESSIONS = {"morning": "FN", "afternoon": "AN"}


def synthetic_dob(roll: str) -> str:
    """Same roll number -> same date, between 2003-01-01 and 2006-12-31."""
    n = int(hashlib.sha256(roll.encode()).hexdigest(), 16) % (4 * 365)
    return (date(2003, 1, 1) + timedelta(days=n)).isoformat()


def session_of(shift: str) -> str:
    for word, code in SESSIONS.items():
        if word in shift.lower():
            return code
    raise ValueError(f"Unknown exam shift: {shift}")


def registrations(exam_date: str) -> list[dict]:
    out = []
    with open(DATA / "students.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.append({
                "registration_id": r["application_id"],
                "version": 1,
                "roll_number": r["roll_number"],
                "full_name": r["name"],
                "email": f"{r['roll_number'].lower()}@example.com",
                "date_of_birth": synthetic_dob(r["roll_number"]),
                "branch": r["branch"],
                "course_code": r["course_code"],
                "course_name": r["subject"],
                "exam_date": exam_date,
                "exam_session": session_of(r["exam_shift"]),
                "needs_accessible_seat": r["is_pwd"].strip().lower() == "yes",
                "status": "confirmed",
                "_original_seat": (r["room_number"], int(r["seat_number"])),
            })
    return out


def load_rooms(session: Session) -> list[Room]:
    for room in session.exec(select(Room)).all():
        session.delete(room)
    session.commit()
    rooms = []
    with open(DATA / "rooms.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            capacity = int(r["capacity"])
            cols = 8
            room = Room(name=r["room_number"], capacity=capacity, rows=-(-capacity // cols), cols=cols,
                        ground_floor=r["floor"].strip().lower() == "ground floor")
            session.add(room)
            rooms.append(room)
    session.commit()
    return rooms


def send_webhooks(url: str, regs: list[dict], delay: float) -> dict:
    secret = get_settings().portal_webhook_secret
    counts: dict[int, int] = {}
    with httpx.Client(timeout=15) as client:
        for i, reg in enumerate(regs, 1):
            data = {k: v for k, v in reg.items() if not k.startswith("_")}
            event = {"event_id": f"evt_ec_{data['registration_id']}_v1", "event_type": "registration.created",
                     "occurred_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "data": data}
            body = json.dumps(event, separators=(",", ":")).encode()
            ts = str(int(time.time()))
            r = client.post(url.rstrip("/") + "/api/integrations/registrations/webhook", content=body,
                            headers={"Content-Type": "application/json", "X-SeatSync-Timestamp": ts,
                                     "X-SeatSync-Signature": sign(secret, ts, body)})
            counts[r.status_code] = counts.get(r.status_code, 0) + 1
            if r.status_code not in (200, 202):
                print(f"  {data['registration_id']} -> {r.status_code} {r.text[:200]}")
            if i % 100 == 0:
                print(f"  sent {i}/{len(regs)}")
            time.sleep(delay)
    return counts


def check_original(session: Session, regs: list[dict], exam_date: str, exam_session: str) -> dict:
    """Run SeatSync's verifier on the seating that ships with the dataset (seat n = row-major in 5 x 8)."""
    rows = []
    for reg in regs:
        room, seat = reg["_original_seat"]
        rows.append(SeatAssignment(plan_id=0, registration_id=reg["registration_id"], roll_number=reg["roll_number"],
                                   course_code=reg["course_code"], accessible=reg["needs_accessible_seat"],
                                   room_name=room, row=(seat - 1) // 8 + 1, col=(seat - 1) % 8 + 1))
    return verify_assignments(session, exam_date, exam_session, rows)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--exam-date", default="2027-04-17")
    p.add_argument("--direct", action="store_true", help="write to the database instead of sending webhooks")
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--delay", type=float, default=0.0, help="seconds between webhooks")
    p.add_argument("--no-reset", action="store_true", help="keep existing data (rooms are still replaced)")
    p.add_argument("--check-original", action="store_true", help="verify the dataset's own room/seat columns")
    args = p.parse_args()

    regs = registrations(args.exam_date)
    bad = [(r["registration_id"], e) for r in regs for e in [validate_registration(
        {k: v for k, v in r.items() if not k.startswith("_")})[1]] if e]
    if bad:
        print(f"{len(bad)} rows fail validation, first: {bad[0]}")
        sys.exit(1)

    if not args.no_reset:
        reset_demo(with_registrations=False)
        print("Database reset (staff accounts kept from .env).")
    with Session(get_engine()) as session:
        rooms = load_rooms(session)
        ground = sum(1 for r in rooms if r.ground_floor)
        print(f"Rooms: {len(rooms)} loaded ({ground} on the ground floor, {sum(r.capacity for r in rooms)} seats).")

    if args.direct:
        with Session(get_engine()) as session:
            for r in regs:
                apply_registration(session, RegistrationData.model_validate(
                    {k: v for k, v in r.items() if not k.startswith("_")}), source="dataset")
            session.commit()
        print(f"Registrations: {len(regs)} written directly.")
    else:
        print(f"Registrations: sending {len(regs)} signed webhooks to {args.url} …")
        try:
            counts = send_webhooks(args.url, regs, args.delay)
        except httpx.HTTPError as exc:
            print(f"Could not reach SeatSync at {args.url} ({exc.__class__.__name__}). Start the backend or use --direct.")
            sys.exit(1)
        print("  responses:", ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))

    logins = _paths.ROOT / "sample_data" / "exam_centre_logins.csv"
    with open(logins, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["roll_number", "date_of_birth", "full_name", "course_code", "needs_accessible_seat"])
        for r in regs:
            w.writerow([r["roll_number"], r["date_of_birth"], r["full_name"], r["course_code"],
                        "yes" if r["needs_accessible_seat"] else "no"])
    print(f"Student logins written to {logins.relative_to(_paths.ROOT)}")
    acc = sum(r["needs_accessible_seat"] for r in regs)
    print(f"Exam: {args.exam_date} FN · {len(regs)} students · {len({r['course_code'] for r in regs})} courses · "
          f"{acc} need an accessible seat")

    if args.check_original:
        with Session(get_engine()) as session:
            res = check_original(session, regs, args.exam_date, "FN")
        print(f"Dataset's own seating, checked by the SeatSync verifier: {res['violation_count']} violation(s)")
        for rule, n in sorted(res["by_rule"].items(), key=lambda kv: -kv[1]):
            print(f"  {rule}: {n}")


if __name__ == "__main__":
    main()
