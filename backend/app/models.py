"""Database tables (SQLModel on SQLite)."""
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: Optional[datetime]) -> Optional[str]:
    """ISO 8601 in UTC with a Z suffix."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class Role:
    STUDENT = "student"
    EXAMCELL = "examcell"
    CONTROLLER = "controller"
    STAFF = (EXAMCELL, CONTROLLER)


class StaffUser(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    full_name: str
    role: str
    password_hash: str
    created_at: datetime = Field(default_factory=utcnow)


class Student(SQLModel, table=True):
    """Student login account, created automatically from registrations."""

    id: Optional[int] = Field(default=None, primary_key=True)
    roll_number: str = Field(index=True, unique=True)
    full_name: str
    email: str
    date_of_birth: str  # ISO date, demo-only credential
    branch: str = ""
    failed_attempts: int = 0
    locked_until: Optional[datetime] = None


class Registration(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    registration_id: str = Field(index=True, unique=True)
    version: int
    roll_number: str = Field(index=True)
    full_name: str
    email: str
    date_of_birth: str
    branch: str
    course_code: str = Field(index=True)
    course_name: str
    exam_date: str = Field(index=True)
    exam_session: str = Field(index=True)
    needs_accessible_seat: bool = False
    status: str = "confirmed"
    source: str = "webhook"
    updated_at: datetime = Field(default_factory=utcnow)


class IngestEvent(SQLModel, table=True):
    """Every registration event that reached SeatSync (webhook, sync or upload)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    event_id: Optional[str] = Field(default=None, index=True)
    event_type: str = ""
    source: str = "webhook"
    outcome: str = "accepted"  # accepted | duplicate | stale | invalid
    registration_id: Optional[str] = None
    roll_number: Optional[str] = None
    course_code: Optional[str] = None
    occurred_at: Optional[str] = None
    received_at: datetime = Field(default_factory=utcnow)
    validated_ms: Optional[float] = None
    ready_ms: Optional[float] = None
    errors: Optional[Any] = Field(default=None, sa_column=Column(JSON))
    raw_payload: Optional[str] = None
    resolved: bool = False


class AppState(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str


class Room(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    capacity: int
    rows: int
    cols: int
    ground_floor: bool = False
    closed: bool = False
    broken_seats: list = Field(default_factory=list, sa_column=Column(JSON))  # [[row, col], ...] 1-based
    created_at: datetime = Field(default_factory=utcnow)


class Rule(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    text: str
    spec: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "pending"  # pending | confirmed | rejected
    understood_by: str = "agent"  # agent | offline
    created_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    confirmed_at: Optional[datetime] = None


class Plan(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    exam_date: str = Field(index=True)
    exam_session: str = Field(index=True)
    version: int
    status: str = "draft"  # draft | pending_approval | published | rejected | superseded
    mode: str = "compact"  # compact | spread
    parent_plan_id: Optional[int] = None
    reason: str = ""
    created_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    verifier: dict = Field(default_factory=dict, sa_column=Column(JSON))
    violation_count: int = 0
    stats: dict = Field(default_factory=dict, sa_column=Column(JSON))
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_comment: Optional[str] = None
    emergency: bool = False
    emergency_reason: Optional[str] = None
    published_at: Optional[datetime] = None


class SeatAssignment(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("plan_id", "registration_id"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(index=True, foreign_key="plan.id")
    registration_id: str = Field(index=True)
    roll_number: str = Field(index=True)
    course_code: str
    accessible: bool = False
    room_name: str
    row: int
    col: int


class ChangeLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    at: datetime = Field(default_factory=utcnow)
    actor: str
    actor_role: str
    action: str
    what: str
    why: str = ""
    plan_id: Optional[int] = None


class Notice(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    roll_number: str = Field(index=True)
    plan_id: Optional[int] = None
    kind: str = "info"  # published | seat_changed
    message: str
    created_at: datetime = Field(default_factory=utcnow)


class AgentRun(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    text: str
    exam_date: str
    exam_session: str
    status: str = "understanding"
    # understanding | needs_clarification | awaiting_confirmation | running | done | failed | cancelled
    offline: bool = False
    change: dict = Field(default_factory=dict, sa_column=Column(JSON))
    question: Optional[str] = None
    steps: list = Field(default_factory=list, sa_column=Column(JSON))
    result: dict = Field(default_factory=dict, sa_column=Column(JSON))
    plan_id: Optional[int] = None
    created_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)
