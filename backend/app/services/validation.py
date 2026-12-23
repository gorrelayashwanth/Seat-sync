"""Registration validation shared by the webhook, Sync now and file upload."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationError, field_validator

EVENT_TYPES = ("registration.created", "registration.updated", "registration.cancelled")


class RegistrationData(BaseModel):
    """The ``data`` object of the portal contract. Text is data, never instructions."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    registration_id: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1)
    roll_number: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_\-/]+$")
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    date_of_birth: date
    branch: str = Field(min_length=1, max_length=40)
    course_code: str = Field(min_length=1, max_length=32)
    course_name: str = Field(min_length=1, max_length=160)
    exam_date: date
    exam_session: Literal["FN", "AN"]
    needs_accessible_seat: bool = False
    status: Literal["confirmed", "cancelled"]

    @field_validator("roll_number", "course_code")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.upper()

    def as_record(self) -> dict:
        d = self.model_dump()
        d["date_of_birth"] = self.date_of_birth.isoformat()
        d["exam_date"] = self.exam_date.isoformat()
        d["email"] = str(self.email)
        return d


class WebhookEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event_id: str = Field(min_length=1, max_length=80)
    event_type: Literal["registration.created", "registration.updated", "registration.cancelled"]
    occurred_at: str
    data: RegistrationData


def field_errors(exc: ValidationError) -> list[dict]:
    """Plain field-level errors suitable for a 422 body and the Needs attention list."""
    out = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()) if p != "body")
        out.append({"field": loc or "(body)", "message": err.get("msg", "invalid")})
    return out


def validate_registration(raw: dict) -> tuple[RegistrationData | None, list[dict]]:
    try:
        return RegistrationData.model_validate(raw), []
    except ValidationError as exc:
        return None, field_errors(exc)
