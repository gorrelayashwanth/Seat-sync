"""Structured seating rules. Staff confirm one of these before it applies."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

RuleKind = Literal[
    "avoid_room", "only_rooms", "leave_row_empty", "no_diagonal", "max_per_room", "not_adjacent_courses",
]

RULE_HELP = {
    "avoid_room": "Students of a course never sit in the listed rooms.",
    "only_rooms": "Students of a course sit only in the listed rooms.",
    "leave_row_empty": "A row in a room stays empty (for example the front row).",
    "no_diagonal": "Same-course students also may not sit diagonally next to each other.",
    "max_per_room": "At most N students in a room (or in every room).",
    "not_adjacent_courses": "Two different courses may not sit directly next to each other.",
}


class RuleSpec(BaseModel):
    kind: RuleKind
    course: Optional[str] = Field(default=None, description="Course code the rule is about, if any")
    courses: list[str] = Field(default_factory=list, description="Exactly two course codes for not_adjacent_courses")
    rooms: list[str] = Field(default_factory=list, description="Room names; empty means every room where allowed")
    row: Optional[int] = Field(default=None, ge=1, description="1-based row number for leave_row_empty")
    max_students: Optional[int] = Field(default=None, ge=0)
    description: str = Field(default="", description="One plain-English sentence restating the rule")

    @model_validator(mode="after")
    def check_shape(self):
        k = self.kind
        if self.course:
            self.course = self.course.upper()
        self.courses = [c.upper() for c in self.courses]
        if k in ("avoid_room", "only_rooms"):
            if not self.course or not self.rooms:
                raise ValueError(f"{k} needs a course and at least one room")
        if k == "leave_row_empty" and (not self.rooms or self.row is None):
            raise ValueError("leave_row_empty needs a room and a row")
        if k == "max_per_room" and self.max_students is None:
            raise ValueError("max_per_room needs max_students")
        if k == "not_adjacent_courses" and len(set(self.courses)) != 2:
            raise ValueError("not_adjacent_courses needs exactly two different course codes")
        return self

    def describe(self) -> str:
        if self.description:
            return self.description
        k = self.kind
        rooms = ", ".join(self.rooms) if self.rooms else "every room"
        if k == "avoid_room":
            return f"{self.course} students never sit in {rooms}."
        if k == "only_rooms":
            return f"{self.course} students sit only in {rooms}."
        if k == "leave_row_empty":
            return f"Row {self.row} stays empty in {rooms}."
        if k == "no_diagonal":
            return f"{self.course or 'Same-course'} students may not sit diagonally next to each other."
        if k == "max_per_room":
            return f"At most {self.max_students} students in {rooms}."
        return f"{self.courses[0]} and {self.courses[1]} students may not sit directly next to each other."
