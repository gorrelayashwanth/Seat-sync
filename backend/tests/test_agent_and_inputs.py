"""Agent privacy + offline parser, rules, upload and Sync now."""
import io

import httpx
import pandas as pd
from sqlmodel import select

from app.agent import offline
from app.agent.llm import redact
from app.demo import demo_registrations
from app.models import Registration


def test_redaction_removes_personal_data():
    text = "Seat CS151 (cs151@example.com, Aarav Arora) late in NOC-CS01, room 204"
    people = {"aarav arora": "CS151", "cs151@example.com": "CS151"}
    out, mapping = redact(text, ["204", "NOC-CS01"], people)
    assert "CS151" not in out and "example.com" not in out and "Aarav" not in out
    assert "NOC-CS01" in out and "204" in out
    assert mapping == {"STUDENT_1": "CS151"}  # one student, one placeholder
    out2, mapping2 = redact("move ZZ999 and unknown@x.org", [], {})
    assert "ZZ999" not in out2 and "unknown@x.org" not in out2 and len(mapping2) == 2


def test_offline_parser():
    rooms = ["201", "202", "203", "204", "205"]
    assert offline.parse_change("Room 204 has no power", rooms).action == "close_room"
    assert offline.parse_change("Reopen room 204", rooms).action == "reopen_room"
    ch = offline.parse_change("In room 203 row 2 seat 5 and row 3 seat 1 are broken", rooms)
    assert ch.action == "mark_seats_broken" and [(s.row, s.seat) for s in ch.seats] == [(2, 5), (3, 1)]
    assert offline.parse_change("please do something", rooms).action == "unclear"


def test_rule_flow_needs_confirmation(examcell, demo_regs):
    r = examcell.post("/api/rules/understand", json={"text": "Keep the front row empty in room 201"}).json()
    assert r["ok"] and r["offline"] and r["rule"]["status"] == "pending"
    assert r["rule"]["spec"]["kind"] == "leave_row_empty" and r["rule"]["spec"]["row"] == 1
    summary = examcell.get("/api/rooms/summary?exam_date=2027-04-17&exam_session=FN").json()
    assert summary["usable_seats"] == 200  # pending rule changes nothing
    rule_id = r["rule"]["id"]
    edited = examcell.put(f"/api/rules/{rule_id}", json={"spec": {**r["rule"]["spec"], "row": 2}}).json()
    assert edited["spec"]["row"] == 2 and edited["status"] == "pending"
    assert examcell.post(f"/api/rules/{rule_id}/confirm").json()["status"] == "confirmed"
    summary = examcell.get("/api/rooms/summary?exam_date=2027-04-17&exam_session=FN").json()
    assert summary["usable_seats"] == 192
    bad = examcell.post("/api/rules/understand", json={"text": "NOC-XX99 only in room 201"}).json()
    assert not bad["ok"]


def test_rooms_save_and_summary(examcell):
    rooms = examcell.get("/api/rooms").json()
    rooms[0]["broken_seats"] = [[1, 1], [1, 2]]
    rooms.append({"name": "206", "capacity": 30, "ground_floor": False})
    saved = examcell.put("/api/rooms", json={"rooms": rooms})
    assert saved.status_code == 200, saved.text
    by_name = {r["name"]: r for r in saved.json()}
    assert by_name["201"]["usable_seats"] == 38
    assert (by_name["206"]["rows"], by_name["206"]["cols"]) == (4, 8)
    assert examcell.put("/api/rooms", json={"rooms": rooms + [rooms[0]]}).status_code == 422


def test_upload_preview_then_confirm(examcell, session):
    rows = demo_registrations()[:4]
    rows.append(dict(rows[0]))  # duplicate in file
    rows.append(dict(rows[1], registration_id="REG777777", exam_session="ZZ"))  # invalid
    df = pd.DataFrame(rows)
    df["needs_accessible_seat"] = df["needs_accessible_seat"].map({True: "yes", False: "no"})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    r = examcell.post("/api/uploads/preview", files={"file": ("regs.xlsx", buf.getvalue(),
                                                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["counts"] == {"duplicate": 2, "ready": 3, "error": 1}
    assert session.exec(select(Registration)).all() == []  # nothing until confirmed
    c = examcell.post(f"/api/uploads/{p['token']}/confirm").json()
    assert c["imported"] == 3
    session.expire_all()
    assert len(session.exec(select(Registration)).all()) == 3
    assert examcell.get("/api/uploads/template").status_code == 200


def test_sync_now_imports_and_skips(examcell, session, monkeypatch):
    regs = demo_registrations()[:150]

    def handler(request: httpx.Request):
        assert request.headers["Authorization"].startswith("Bearer ")
        start = int(request.url.params.get("cursor") or 0)
        items = regs[start:start + 100]
        nxt = str(start + 100) if start + 100 < len(regs) else None
        return httpx.Response(200, json={"items": items, "next_cursor": nxt})

    real = httpx.Client
    monkeypatch.setattr("app.routers.integrations.httpx.Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    first = examcell.post("/api/integrations/sync").json()
    assert first == {"pages": 2, "fetched": 150, "imported": 150, "up_to_date": 0, "invalid": 0}
    second = examcell.post("/api/integrations/sync").json()
    assert second["imported"] == 0 and second["up_to_date"] == 150
    session.expire_all()
    assert len(session.exec(select(Registration)).all()) == 150


def test_dashboard(examcell, controller, demo_regs):
    d = examcell.get("/api/dashboard").json()
    assert d["capacity"]["registered"] == 150 and d["capacity"]["usable_seats"] == 200
    assert d["next_action"]["to"] == "/plan"
    assert controller.get("/api/dashboard").status_code == 200
