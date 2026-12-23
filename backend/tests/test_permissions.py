"""A student gets 403 on every staff API; nobody sees another student's seat."""
import re

from app.main import app
from tests.conftest import dob_of, student_login

PUBLIC = {"/api/auth/staff/login", "/api/auth/student/login", "/api/auth/me", "/api/health",
          "/api/integrations/registrations/webhook"}
STUDENT_ALLOWED = {"/api/student/me", "/api/student/hall-ticket/{registration_id}", "/api/auth/logout"}
CONTROLLER_FORBIDDEN = {  # exam cell only
    ("POST", "/api/integrations/sync"), ("POST", "/api/integrations/needs-attention/{event_id}/resolve"),
    ("GET", "/api/uploads/template"), ("POST", "/api/uploads/preview"), ("POST", "/api/uploads/{token}/confirm"),
    ("PUT", "/api/rooms"), ("POST", "/api/rules/understand"), ("PUT", "/api/rules/{rule_id}"),
    ("POST", "/api/rules/{rule_id}/confirm"), ("DELETE", "/api/rules/{rule_id}"), ("POST", "/api/plans/generate"),
    ("POST", "/api/plans/{plan_id}/submit"), ("POST", "/api/agent/runs"), ("POST", "/api/agent/runs/{run_id}/confirm"),
    ("POST", "/api/agent/runs/{run_id}/cancel"),
}


def staff_routes():
    """Every API route the server exposes (from its OpenAPI schema), minus public and student ones."""
    for path, ops in app.openapi()["paths"].items():
        if path.startswith("/api") and path not in PUBLIC and path not in STUDENT_ALLOWED:
            for method in ops:
                yield method.upper(), path


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_there_are_many_staff_routes():
    assert len(list(staff_routes())) >= 30


def test_no_login_gets_401_everywhere(anon):
    for method, path in staff_routes():
        r = anon.request(method, concrete(path))
        assert r.status_code == 401, (method, path, r.status_code)
    assert anon.get("/api/student/me").status_code == 401


def test_student_gets_403_on_every_staff_api(demo_regs):
    student = student_login("CS001", dob_of(demo_regs, "CS001"))
    checked = 0
    for method, path in staff_routes():
        r = student.request(method, concrete(path))
        assert r.status_code == 403, (method, path, r.status_code, r.text)
        checked += 1
    assert checked >= 30


def test_controller_is_read_only_where_required(controller):
    for method, path in CONTROLLER_FORBIDDEN:
        r = controller.request(method, concrete(path))
        assert r.status_code == 403, (method, path, r.status_code)


def test_staff_cannot_use_student_pages(examcell, controller):
    for api in (examcell, controller):
        assert api.get("/api/student/me").status_code == 403


def test_student_sees_only_own_identity(demo_regs):
    me = student_login("CS002", dob_of(demo_regs, "CS002"))
    r = me.get("/api/student/me")
    assert r.status_code == 200
    assert r.json()["roll_number"] == "CS002"
    # Query parameters cannot switch identity.
    r = me.get("/api/student/me?roll_number=CS003")
    assert r.json()["roll_number"] == "CS002"
    # Another student's hall ticket is indistinguishable from a missing one.
    other = next(x for x in demo_regs if x["roll_number"] == "CS003")
    assert me.get(f"/api/student/hall-ticket/{other['registration_id']}").status_code == 404


def test_examcell_cannot_approve(examcell, demo_regs):
    plan = examcell.post("/api/plans/generate", json={"exam_date": "2027-04-17", "exam_session": "FN",
                                                      "mode": "compact"}).json()
    assert plan["ok"], plan
    assert examcell.post(f"/api/plans/{plan['plan_id']}/submit").status_code == 200
    r = examcell.post(f"/api/plans/{plan['plan_id']}/approve", json={"comment": "self-approve"})
    assert r.status_code == 403
    r = examcell.post(f"/api/plans/{plan['plan_id']}/reject", json={"comment": "x"})
    assert r.status_code == 403


def test_state_change_without_csrf_is_rejected(examcell):
    r = examcell.c.put("/api/rooms", json={"rooms": []})  # raw client: no CSRF header
    assert r.status_code == 403
    assert "CSRF" in r.json()["detail"]


def test_wrong_staff_password(anon):
    r = anon.post("/api/auth/staff/login", json={"email": "examcell@example.com", "password": "nope"})
    assert r.status_code == 401


def test_student_lockout_after_five_failures(anon, demo_regs):
    for _ in range(5):
        r = anon.post("/api/auth/student/login", json={"roll_number": "CS004", "date_of_birth": "1999-01-01"})
        assert r.status_code == 401
    r = anon.post("/api/auth/student/login", json={"roll_number": "CS004",
                                                   "date_of_birth": dob_of(demo_regs, "CS004")})
    assert r.status_code == 423


def test_session_cookie_flags(anon):
    r = anon.post("/api/auth/staff/login", json={"email": "examcell@example.com", "password": "exam-pass"})
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("seatsync_session="))
    assert "HttpOnly" in session_cookie
    assert "SameSite=lax" in session_cookie or "samesite=lax" in session_cookie.lower()
    assert "Max-Age=7200" in session_cookie


def test_staff_lockout_after_five_failures(anon):
    from app.routers import auth
    auth._staff_failures.clear()
    for _ in range(5):
        r = anon.post("/api/auth/staff/login", json={"email": "controller@example.com", "password": "wrong"})
        assert r.status_code == 401
    r = anon.post("/api/auth/staff/login", json={"email": "controller@example.com", "password": "ctrl-pass"})
    assert r.status_code == 423
    auth._staff_failures.clear()


def test_event_poll_fallback(examcell, anon):
    from app.services import events
    start = examcell.get("/api/events/poll").json()["latest"]
    events.publish("test", {"n": 1})
    got = examcell.get(f"/api/events/poll?after={start}").json()["messages"]
    assert [m["channel"] for m in got] == ["test"]
    assert anon.get("/api/events/poll").status_code == 401
