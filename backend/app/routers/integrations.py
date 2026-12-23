import json
import time
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlmodel import Session, func, select

from ..config import get_settings
from ..db import get_session
from ..models import AppState, IngestEvent, Registration, Role, iso, utcnow
from ..security import Principal, require
from ..services import events
from ..services.ingest import event_to_dict, process_event
from ..services.planner import log_change
from ..services.signing import check

router = APIRouter(prefix="/api/integrations", tags=["integrations"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


@router.post("/registrations/webhook")
async def registration_webhook(request: Request, session: Session = Depends(get_session)):
    started = time.perf_counter()
    settings = get_settings()
    body = await request.body()
    problem = check(settings.portal_webhook_secret, request.headers.get("X-SeatSync-Timestamp"),
                    request.headers.get("X-SeatSync-Signature"), body, settings.webhook_max_age_seconds)
    if problem:
        raise HTTPException(status_code=401, detail=f"Rejected: {problem}.")
    text = body.decode("utf-8", errors="replace")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = {"_unparsed": True}
        code, result = process_event(session, payload, "webhook", raw_text=text, started=started)
        return JSONResponse(status_code=422, content={"status": "invalid",
                                                      "errors": [{"field": "(body)", "message": "Body is not valid JSON"}]})
    code, result = process_event(session, payload, "webhook", raw_text=text, started=started)
    _set_state(session, "last_webhook_at", iso(utcnow()))
    return JSONResponse(status_code=code, content=result)


def _set_state(session: Session, key: str, value: str) -> None:
    row = session.get(AppState, key)
    if row is None:
        row = AppState(key=key, value=value)
    row.value = value
    session.add(row)
    session.commit()


def _get_state(session: Session, key: str) -> str | None:
    row = session.get(AppState, key)
    return row.value if row else None


@router.post("/sync")
def sync_now(principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    """Pull every registration from the portal and import anything new or changed."""
    settings = get_settings()
    cursor = None
    pages = fetched = imported = up_to_date = invalid = 0
    events.publish("sync", {"state": "started"})
    try:
        with httpx.Client(timeout=15) as client:
            while True:
                params = {"limit": 100}
                if cursor:
                    params["cursor"] = cursor
                resp = client.get(f"{settings.portal_base_url.rstrip('/')}/api/registrations", params=params,
                                  headers={"Authorization": f"Bearer {settings.portal_api_key}"})
                if resp.status_code != 200:
                    raise HTTPException(status_code=502, detail=f"Portal answered {resp.status_code}.")
                page = resp.json()
                pages += 1
                for item in page.get("items", []):
                    fetched += 1
                    stored = None
                    if isinstance(item, dict) and item.get("registration_id"):
                        stored = session.exec(select(Registration).where(
                            Registration.registration_id == str(item["registration_id"]))).first()
                    try:
                        version = int(item.get("version"))
                    except (TypeError, ValueError, AttributeError):
                        version = None
                    if stored is not None and version is not None and version <= stored.version:
                        up_to_date += 1
                        continue
                    status = item.get("status") if isinstance(item, dict) else None
                    envelope = {
                        "event_id": f"sync-{item.get('registration_id', 'unknown')}-v{item.get('version', '?')}"
                        if isinstance(item, dict) else "sync-invalid",
                        "event_type": "registration.cancelled" if status == "cancelled" else
                        ("registration.updated" if stored else "registration.created"),
                        "occurred_at": iso(utcnow()),
                        "data": item,
                    }
                    code, _ = process_event(session, envelope, "sync")
                    if code == 202:
                        imported += 1
                    elif code == 422:
                        invalid += 1
                    else:
                        up_to_date += 1
                cursor = page.get("next_cursor")
                if not cursor or pages > 1000:
                    break
    except httpx.HTTPError as exc:
        events.publish("sync", {"state": "failed"})
        raise HTTPException(status_code=502, detail=f"Could not reach the registration portal: {exc.__class__.__name__}.")
    _set_state(session, "last_sync_at", iso(utcnow()))
    summary = {"pages": pages, "fetched": fetched, "imported": imported, "up_to_date": up_to_date, "invalid": invalid}
    log_change(session, principal.login, principal.role, "registrations.sync",
               f"Sync now: {fetched} fetched, {imported} imported, {up_to_date} already up to date, {invalid} invalid.")
    events.publish("sync", {"state": "finished", **summary})
    return summary


@router.get("/status")
def integration_status(_: Principal = require(*STAFF), session: Session = Depends(get_session)):
    last = session.exec(select(IngestEvent).where(IngestEvent.source == "webhook")
                        .order_by(IngestEvent.received_at.desc())).first()
    accepted = session.exec(select(func.count()).select_from(IngestEvent)
                            .where(IngestEvent.outcome == "accepted")).one()
    attention = session.exec(select(func.count()).select_from(IngestEvent)
                             .where(IngestEvent.outcome == "invalid", IngestEvent.resolved == False)).one()  # noqa: E712
    regs = session.exec(select(func.count()).select_from(Registration)
                        .where(Registration.status == "confirmed")).one()
    seconds_since = None
    if last is not None:
        seconds_since = round((utcnow() - last.received_at).total_seconds(), 1)
    return {
        "accepted_events": accepted,
        "confirmed_registrations": regs,
        "needs_attention": attention,
        "last_received_at": (iso(last.received_at)) if last else None,
        "seconds_since_last": seconds_since,
        "last_sync_at": _get_state(session, "last_sync_at"),
        "server_time": iso(utcnow()),
    }


@router.get("/events")
def recent_events(limit: int = 50, _: Principal = require(*STAFF), session: Session = Depends(get_session)):
    limit = max(1, min(limit, 200))
    rows = session.exec(select(IngestEvent).order_by(IngestEvent.id.desc()).limit(limit)).all()
    return [event_to_dict(r) for r in rows]


@router.get("/needs-attention")
def needs_attention(_: Principal = require(*STAFF), session: Session = Depends(get_session)):
    rows = session.exec(select(IngestEvent).where(IngestEvent.outcome == "invalid", IngestEvent.resolved == False)  # noqa: E712
                        .order_by(IngestEvent.id.desc())).all()
    out = []
    for r in rows:
        d = event_to_dict(r)
        d["raw_payload"] = (r.raw_payload or "")[:2000]
        out.append(d)
    return out


@router.post("/needs-attention/{event_id}/resolve")
def resolve_attention(event_id: int, principal: Principal = require(Role.EXAMCELL),
                      session: Session = Depends(get_session)):
    ev = session.get(IngestEvent, event_id)
    if ev is None or ev.outcome != "invalid":
        raise HTTPException(status_code=404, detail="Not found.")
    ev.resolved = True
    session.add(ev)
    session.commit()
    log_change(session, principal.login, principal.role, "registrations.attention_resolved",
               f"Marked invalid event {ev.event_id or ev.id} as handled.")
    return {"ok": True}
