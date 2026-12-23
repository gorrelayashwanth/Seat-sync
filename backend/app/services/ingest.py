"""One ingest path for every source: webhook, Sync now and file upload."""
import json
import time
from typing import Optional

from pydantic import ValidationError
from sqlmodel import Session, select

from ..models import IngestEvent, Registration, Student, iso, utcnow
from . import events
from .validation import RegistrationData, WebhookEnvelope, field_errors


def event_to_dict(ev: IngestEvent) -> dict:
    return {
        "id": ev.id,
        "event_id": ev.event_id,
        "event_type": ev.event_type,
        "source": ev.source,
        "outcome": ev.outcome,
        "registration_id": ev.registration_id,
        "roll_number": ev.roll_number,
        "course_code": ev.course_code,
        "occurred_at": ev.occurred_at,
        "received_at": iso(ev.received_at),
        "validated_ms": ev.validated_ms,
        "ready_ms": ev.ready_ms,
        "errors": ev.errors,
        "resolved": ev.resolved,
    }


def upsert_student(session: Session, data: RegistrationData) -> None:
    student = session.exec(select(Student).where(Student.roll_number == data.roll_number)).first()
    if student is None:
        student = Student(
            roll_number=data.roll_number, full_name=data.full_name, email=str(data.email),
            date_of_birth=data.date_of_birth.isoformat(), branch=data.branch,
        )
    else:
        student.full_name = data.full_name
        student.email = str(data.email)
        student.date_of_birth = data.date_of_birth.isoformat()
        student.branch = data.branch
    session.add(student)


def apply_registration(session: Session, data: RegistrationData, source: str,
                       force_cancel: bool = False) -> str:
    """Store a validated registration. Returns 'created', 'updated' or 'stale'."""
    record = data.as_record()
    if force_cancel:
        record["status"] = "cancelled"
    existing = session.exec(
        select(Registration).where(Registration.registration_id == data.registration_id)
    ).first()
    if existing is not None and data.version <= existing.version:
        return "stale"
    if existing is None:
        reg = Registration(**record, source=source)
        outcome = "created"
    else:
        reg = existing
        for k, v in record.items():
            setattr(reg, k, v)
        reg.source = source
        reg.updated_at = utcnow()
        outcome = "updated"
    session.add(reg)
    upsert_student(session, data)
    return outcome


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def process_event(session: Session, payload: object, source: str,
                  raw_text: Optional[str] = None, started: Optional[float] = None) -> tuple[int, dict]:
    """Validate and store one portal event. Returns (http_status, body)."""
    t0 = started if started is not None else time.perf_counter()
    received_at = utcnow()
    ev = IngestEvent(source=source, received_at=received_at,
                     raw_payload=(raw_text if raw_text is not None else json.dumps(payload, default=str))[:20000])
    if isinstance(payload, dict):
        ev.event_id = str(payload.get("event_id") or "")[:80] or None
        ev.event_type = str(payload.get("event_type") or "")[:40]
        ev.occurred_at = str(payload.get("occurred_at") or "")[:40] or None
        d = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        ev.registration_id = str(d.get("registration_id") or "")[:64] or None
        ev.roll_number = str(d.get("roll_number") or "")[:32].upper() or None
        ev.course_code = str(d.get("course_code") or "")[:32].upper() or None

    try:
        envelope = WebhookEnvelope.model_validate(payload)
    except ValidationError as exc:
        ev.outcome = "invalid"
        ev.errors = field_errors(exc)
        ev.validated_ms = _ms(t0)
        session.add(ev)
        session.commit()
        session.refresh(ev)
        events.publish("ingest", event_to_dict(ev))
        return 422, {"status": "invalid", "errors": ev.errors}

    ev.validated_ms = _ms(t0)
    duplicate = session.exec(
        select(IngestEvent).where(IngestEvent.event_id == envelope.event_id,
                                  IngestEvent.outcome.in_(["accepted", "stale"]))
    ).first()
    if duplicate is not None:
        ev.outcome = "duplicate"
        ev.ready_ms = _ms(t0)
        session.add(ev)
        session.commit()
        session.refresh(ev)
        events.publish("ingest", event_to_dict(ev))
        return 200, {"status": "duplicate", "detail": "event_id already processed"}

    outcome = apply_registration(session, envelope.data, source,
                                 force_cancel=envelope.event_type == "registration.cancelled")
    ev.outcome = "stale" if outcome == "stale" else "accepted"
    session.add(ev)
    session.commit()
    ev.ready_ms = _ms(t0)
    session.add(ev)
    session.commit()
    session.refresh(ev)
    events.publish("ingest", event_to_dict(ev))
    if outcome == "stale":
        return 200, {"status": "ignored", "detail": "version is not newer than the stored one"}
    return 202, {"status": "accepted", "result": outcome}
