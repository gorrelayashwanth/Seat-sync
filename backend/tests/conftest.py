import os

os.environ["FORCE_OFFLINE_AGENT"] = "true"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["PORTAL_WEBHOOK_SECRET"] = "test-secret"
os.environ["EXAMCELL_PASSWORD"] = "exam-pass"
os.environ["CONTROLLER_PASSWORD"] = "ctrl-pass"
os.environ["SESSION_SECRET"] = "test-session-secret"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel, create_engine  # noqa: E402

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.demo import demo_registrations, seed_rooms, seed_staff  # noqa: E402
from app.main import app  # noqa: E402
from app.security import CSRF_COOKIE, CSRF_HEADER  # noqa: E402
from app.services.ingest import apply_registration  # noqa: E402
from app.services.validation import RegistrationData  # noqa: E402

get_settings.cache_clear()


@pytest.fixture()
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", connect_args={"check_same_thread": False})
    db.set_engine(eng)
    from app import models  # noqa: F401
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        seed_staff(s)
        seed_rooms(s)
    yield eng
    eng.dispose()


@pytest.fixture()
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture()
def demo_regs(session):
    for raw in demo_registrations():
        apply_registration(session, RegistrationData.model_validate(raw), source="seed")
    session.commit()
    return demo_registrations()


class Api:
    """A logged-in browser: keeps cookies and sends the CSRF header."""

    def __init__(self, client: TestClient):
        self.c = client

    def _headers(self):
        token = self.c.cookies.get(CSRF_COOKIE)
        return {CSRF_HEADER: token} if token else {}

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, **kw):
        return self.c.post(url, headers={**self._headers(), **kw.pop("headers", {})}, **kw)

    def put(self, url, **kw):
        return self.c.put(url, headers={**self._headers(), **kw.pop("headers", {})}, **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers={**self._headers(), **kw.pop("headers", {})}, **kw)

    def request(self, method, url, **kw):
        return self.c.request(method, url, headers={**self._headers(), **kw.pop("headers", {})}, **kw)


def _client():
    return TestClient(app)


@pytest.fixture()
def anon(engine):
    return Api(_client())


@pytest.fixture()
def examcell(engine):
    api = Api(_client())
    r = api.post("/api/auth/staff/login", json={"email": "examcell@example.com", "password": "exam-pass"})
    assert r.status_code == 200, r.text
    return api


@pytest.fixture()
def controller(engine):
    api = Api(_client())
    r = api.post("/api/auth/staff/login", json={"email": "controller@example.com", "password": "ctrl-pass"})
    assert r.status_code == 200, r.text
    return api


def student_login(roll: str, dob: str) -> Api:
    api = Api(_client())
    r = api.post("/api/auth/student/login", json={"roll_number": roll, "date_of_birth": dob})
    assert r.status_code == 200, r.text
    return api


def dob_of(regs, roll):
    return next(r["date_of_birth"] for r in regs if r["roll_number"] == roll)
