"""What the language model may return. Validated with Pydantic; never seat assignments."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

ChangeAction = Literal[
    "close_room", "reopen_room", "mark_seats_broken", "add_room", "add_late_registration",
    "cancel_registration", "add_rule", "unclear",
]
RuleKindOrUnclear = Literal[
    "avoid_room", "only_rooms", "leave_row_empty", "no_diagonal", "max_per_room", "not_adjacent_courses", "unclear",
]


class SeatRef(BaseModel):
    row: int = Field(description="1-based row number, front row is 1")
    seat: int = Field(description="1-based seat number within the row, from the left")


class UnderstoodChange(BaseModel):
    action: ChangeAction = Field(description="The single change the staff member asked for")
    room: Optional[str] = Field(default=None, description="Room name exactly as listed in rooms, if the change is about a room")
    seats: list[SeatRef] = Field(default_factory=list, description="Seats for mark_seats_broken")
    capacity: Optional[int] = Field(default=None, description="Seat count for add_room")
    ground_floor: Optional[bool] = Field(default=None, description="For add_room: is it on the ground floor")
    student_ref: Optional[str] = Field(default=None, description="A STUDENT_n placeholder from the sentence, if any")
    rule_kind: Optional[RuleKindOrUnclear] = Field(default=None, description="For add_rule")
    rule_course: Optional[str] = None
    rule_courses: list[str] = Field(default_factory=list)
    rule_rooms: list[str] = Field(default_factory=list)
    rule_row: Optional[int] = None
    rule_max_students: Optional[int] = None
    question: Optional[str] = Field(default=None, description="If unclear, one short question to ask the staff member")
    summary: str = Field(description="One plain-English sentence saying what will change")


class UnderstoodRule(BaseModel):
    kind: RuleKindOrUnclear
    course: Optional[str] = None
    courses: list[str] = Field(default_factory=list)
    rooms: list[str] = Field(default_factory=list)
    row: Optional[int] = None
    max_students: Optional[int] = None
    description: str = Field(description="One plain-English sentence restating the rule")
    question: Optional[str] = Field(default=None, description="If unclear, one short question to ask")
