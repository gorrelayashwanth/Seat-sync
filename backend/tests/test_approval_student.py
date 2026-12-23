"""Approval flow and the student's My seat page."""
from sqlmodel import select

from app.models import ChangeLog, Room
from tests.conftest import dob_of, student_login

DATE, SESSION = "2027-04-17", "FN"


def make_plan(examcell, mode="spread"):
    out = examcell.post("/api/plans/generate", json={"exam_date": DATE, "exam_session": SESSION, "mode": mode}).json()
    assert out["ok"], out
    return out["plan_id"]


def test_student_sees_no_seat_before_approval(examcell, controller, demo_regs):
    student = student_login("EC003", dob_of(demo_regs, "EC003"))
    exams = student.get("/api/student/me").json()["exams"]
    assert len(exams) == 1 and exams[0]["published"] is False and exams[0]["seat"] is None

    plan_id = make_plan(examcell)
    assert student.get("/api/student/me").json()["exams"][0]["seat"] is None  # draft: hidden
    assert examcell.post(f"/api/plans/{plan_id}/submit").status_code == 200
    assert student.get("/api/student/me").json()["exams"][0]["seat"] is None  # pending: hidden
    reg_id = exams[0]["registration_id"]
    assert student.get(f"/api/student/hall-ticket/{reg_id}").status_code == 409

    r = controller.post(f"/api/plans/{plan_id}/approve", json={"comment": "Looks good"})
    assert r.status_code == 200 and r.json()["status"] == "published"
    exam = student.get("/api/student/me").json()["exams"][0]
    assert exam["published"] is True and exam["seat"]["room"] in {"201", "202", "203", "204", "205"}
    pdf = student.get(f"/api/student/hall-ticket/{reg_id}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_reject_needs_comment_and_keeps_seats_hidden(examcell, controller, demo_regs):
    plan_id = make_plan(examcell)
    examcell.post(f"/api/plans/{plan_id}/submit")
    assert controller.post(f"/api/plans/{plan_id}/reject", json={"comment": ""}).status_code == 422
    r = controller.post(f"/api/plans/{plan_id}/reject", json={"comment": "Use fewer rooms"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    student = student_login("CS010", dob_of(demo_regs, "CS010"))
    assert student.get("/api/student/me").json()["exams"][0]["seat"] is None


def test_seat_change_notice_after_replan(examcell, controller, session, demo_regs):
    plan_id = make_plan(examcell)
    examcell.post(f"/api/plans/{plan_id}/submit")
    controller.post(f"/api/plans/{plan_id}/approve", json={"comment": "ok"})
    detail = examcell.get(f"/api/plans/{plan_id}").json()
    in_204 = next(a for a in detail["assignments"] if a["room"] == "204")
    stays = next(a for a in detail["assignments"] if a["room"] == "201")

    run = examcell.post("/api/agent/runs", json={"text": "Room 204 has no power", "exam_date": DATE,
                                                 "exam_session": SESSION}).json()
    assert run["status"] == "awaiting_confirmation" and run["offline"] is True
    assert run["change"]["action"] == "close_room" and run["change"]["room"] == "204"
    run = examcell.post(f"/api/agent/runs/{run['id']}/confirm?wait=true").json()
    run = examcell.get(f"/api/agent/runs/{run['id']}").json()
    assert run["status"] == "done", run["steps"]
    new_id = run["plan_id"]
    new = examcell.get(f"/api/plans/{new_id}").json()
    assert new["plan"]["status"] == "pending_approval" and new["plan"]["violation_count"] == 0
    moved = new["diff_parent"]["moved"]
    assert len(moved) == new["plan"]["stats"]["moved"]

    moved_student = student_login(in_204["roll_number"], dob_of(demo_regs, in_204["roll_number"]))
    before = moved_student.get("/api/student/me").json()["exams"][0]
    assert before["seat"]["room"] == "204" and before["changed"] is False  # new plan not approved yet

    controller.post(f"/api/plans/{new_id}/approve", json={"comment": "power cut"})
    after = moved_student.get("/api/student/me").json()
    exam = after["exams"][0]
    assert exam["changed"] is True and exam["seat"]["room"] != "204" and exam["previous_seat"]["room"] == "204"
    assert any(n["kind"] == "seat_changed" for n in after["notices"])

    unaffected = student_login(stays["roll_number"], dob_of(demo_regs, stays["roll_number"]))
    if stays["roll_number"] not in {m["roll_number"] for m in moved}:
        assert unaffected.get("/api/student/me").json()["exams"][0]["changed"] is False

    actions = [c.action for c in session.exec(select(ChangeLog)).all()]
    for a in ("plan.generated", "plan.submitted", "plan.approved", "agent.close_room", "plan.replanned"):
        assert a in actions
    assert session.exec(select(Room).where(Room.name == "204")).one().closed


def test_emergency_publish_needs_reason_for_examcell(examcell, demo_regs):
    plan_id = make_plan(examcell)
    assert examcell.post(f"/api/plans/{plan_id}/emergency-publish", json={"reason": " "}).status_code == 422
    r = examcell.post(f"/api/plans/{plan_id}/emergency-publish", json={"reason": "Controller unreachable"})
    assert r.status_code == 200 and r.json()["status"] == "published" and r.json()["emergency"] is True


def test_agent_asks_instead_of_guessing(examcell, demo_regs):
    run = examcell.post("/api/agent/runs", json={"text": "Room 999 has no power", "exam_date": DATE,
                                                 "exam_session": SESSION}).json()
    assert run["status"] == "needs_clarification" and "999" in run["question"]
    run = examcell.post("/api/agent/runs", json={"text": "make it better", "exam_date": DATE,
                                                 "exam_session": SESSION}).json()
    assert run["status"] == "needs_clarification"
    assert examcell.post(f"/api/agent/runs/{run['id']}/confirm").status_code == 409


def test_room_pdf(examcell, demo_regs):
    plan_id = make_plan(examcell)
    r = examcell.get(f"/api/plans/{plan_id}/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = examcell.get(f"/api/plans/{plan_id}/pdf?room=201")
    assert r.status_code == 200
