"""Excel/CSV upload (backup input). Same validation and tables as the webhook."""
import io
import secrets
import threading
import time
from collections import Counter

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlmodel import Session, select

from ..db import get_session
from ..models import Registration, Role
from ..security import Principal, require
from ..services.ingest import process_event
from ..services.planner import log_change
from ..services.validation import validate_registration

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

COLUMNS = ["registration_id", "version", "roll_number", "full_name", "email", "date_of_birth", "branch",
           "course_code", "course_name", "exam_date", "exam_session", "needs_accessible_seat", "status"]
MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024
_previews: dict[str, dict] = {}
_lock = threading.Lock()


def template_frame() -> pd.DataFrame:
    return pd.DataFrame([{
        "registration_id": "REG900001", "version": 1, "roll_number": "CS901", "full_name": "Sample Student",
        "email": "cs901@example.com", "date_of_birth": "2006-01-01", "branch": "CSE", "course_code": "NOC-CS01",
        "course_name": "Programming in Java", "exam_date": "2027-04-17", "exam_session": "FN",
        "needs_accessible_seat": "no", "status": "confirmed",
    }], columns=COLUMNS)


@router.get("/template")
def download_template(_: Principal = require(Role.EXAMCELL)):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        template_frame().to_excel(writer, index=False, sheet_name="registrations")
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": "attachment; filename=seatsync_registrations_template.xlsx"})


def _cell(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, pd.Timestamp):
        return v.date().isoformat()
    if hasattr(v, "isoformat") and not isinstance(v, str):
        try:
            return v.isoformat()[:10]
        except Exception:
            return str(v)
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return str(v).strip() if isinstance(v, str) else v


def _bool(v):
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    s = str(v).strip().lower()
    if s in ("yes", "y", "true", "1"):
        return True
    if s in ("no", "n", "false", "0", ""):
        return False
    return v  # let validation report it


def read_rows(filename: str, content: bytes) -> list[dict]:
    name = (filename or "").lower()
    # Everything is read as plain text cells: file content is data, never instructions.
    if name.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    elif name.endswith((".xlsx", ".xlsm")):
        df = pd.read_excel(io.BytesIO(content), dtype=object, engine="openpyxl")
    else:
        raise HTTPException(status_code=400, detail="Upload a .csv or .xlsx file.")
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    missing = [c for c in COLUMNS if c not in df.columns and c not in ("version", "needs_accessible_seat", "status")]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing columns: {', '.join(missing)}.")
    if len(df) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Too many rows (max {MAX_ROWS}).")
    rows = []
    for _, rec in df.iterrows():
        row = {c: _cell(rec.get(c)) for c in COLUMNS if c in df.columns}
        row.setdefault("version", 1)
        row["version"] = row.get("version") or 1
        row["status"] = row.get("status") or "confirmed"
        row["needs_accessible_seat"] = _bool(row.get("needs_accessible_seat"))
        rows.append(row)
    return rows


@router.post("/preview")
async def preview_upload(file: UploadFile = File(...), principal: Principal = require(Role.EXAMCELL),
                         session: Session = Depends(get_session)):
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="File is larger than 5 MB.")
    try:
        rows = read_rows(file.filename, content)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="The file could not be read. Use the template.")
    id_counts = Counter(str(r.get("registration_id") or "") for r in rows)
    slot_counts = Counter((str(r.get("roll_number") or "").upper(), str(r.get("exam_date")), str(r.get("exam_session")))
                          for r in rows if r.get("status", "confirmed") == "confirmed")
    out, ready = [], []
    for i, raw in enumerate(rows, start=2):  # row 1 is the header
        data, errors = validate_registration(raw)
        notes = []
        state = "ready"
        if errors:
            state = "error"
        elif id_counts[data.registration_id] > 1:
            state = "duplicate"
            notes.append("registration_id appears more than once in this file")
        else:
            stored = session.exec(select(Registration).where(
                Registration.registration_id == data.registration_id)).first()
            if stored is not None and data.version <= stored.version:
                state = "skip"
                notes.append(f"already stored at version {stored.version}")
            if data.status == "confirmed" and slot_counts[(data.roll_number, data.exam_date.isoformat(),
                                                           data.exam_session)] > 1:
                notes.append("same roll number has another exam in this session (clash)")
        out.append({"row": i, "state": state, "data": raw, "errors": errors, "notes": notes})
        if state == "ready":
            ready.append(data.as_record())
    token = secrets.token_urlsafe(16)
    with _lock:
        for k in [k for k, v in _previews.items() if time.time() - v["at"] > 3600]:
            _previews.pop(k, None)
        _previews[token] = {"at": time.time(), "rows": ready, "by": principal.login, "file": file.filename}
    counts = Counter(r["state"] for r in out)
    return {"token": token, "file": file.filename, "total": len(out), "counts": dict(counts), "rows": out[:1000]}


@router.post("/{token}/confirm")
def confirm_upload(token: str, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    with _lock:
        prev = _previews.pop(token, None)
    if prev is None or prev["by"] != principal.login:
        raise HTTPException(status_code=404, detail="This preview has expired. Upload the file again.")
    imported = skipped = 0
    for record in prev["rows"]:
        envelope = {
            "event_id": f"upload-{token[:8]}-{record['registration_id']}-v{record['version']}",
            "event_type": "registration.cancelled" if record["status"] == "cancelled" else "registration.created",
            "occurred_at": "",
            "data": record,
        }
        code, _ = process_event(session, envelope, "upload")
        if code == 202:
            imported += 1
        else:
            skipped += 1
    log_change(session, principal.login, principal.role, "registrations.upload",
               f"Imported {imported} registration(s) from {prev['file']} ({skipped} skipped).")
    return {"imported": imported, "skipped": skipped}
