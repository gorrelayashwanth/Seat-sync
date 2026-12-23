"""Small rule-based parser used when there is no API key or no internet."""
import re

from .schemas import SeatRef, UnderstoodChange, UnderstoodRule

CLOSE_WORDS = r"(no power|power cut|closed?|closing|unavailable|not available|flood\w*|leak\w*|out of (service|order)|" \
              r"shut|cannot be used|can't be used|unusable|locked)"
REOPEN_WORDS = r"(re-?open\w*|back (in use|online)|available again|open again|is fixed|repaired|power (is )?back)"


def _room_in(text: str, rooms: list[str]) -> str | None:
    m = re.search(r"\b(?:room|hall|rm)\s*#?\s*([A-Za-z0-9\-]+)", text, re.I)
    if m:
        return m.group(1)
    for r in sorted(rooms, key=len, reverse=True):
        if re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", text, re.I):
            return r
    return None


def parse_change(text: str, rooms: list[str]) -> UnderstoodChange:
    t = text.strip()
    room = _room_in(t, rooms)
    seat_pairs = re.findall(r"row\s*(\d+)\s*,?\s*seat\s*(\d+)", t, re.I)
    seat_pairs += re.findall(r"\bR(\d+)\s*S(\d+)\b", t, re.I)
    if re.search(r"\bbroken\b|\bdamaged\b|\bmissing\b", t, re.I) and seat_pairs:
        seats = [SeatRef(row=int(r), seat=int(s)) for r, s in seat_pairs]
        return UnderstoodChange(action="mark_seats_broken", room=room, seats=seats,
                                summary=f"Mark {len(seats)} seat(s) in Room {room} as broken.")
    if room and re.search(REOPEN_WORDS, t, re.I):
        return UnderstoodChange(action="reopen_room", room=room, summary=f"Reopen Room {room}.")
    if room and re.search(CLOSE_WORDS, t, re.I):
        return UnderstoodChange(action="close_room", room=room, summary=f"Close Room {room} and move its students.")
    return UnderstoodChange(
        action="unclear",
        question="Offline mode understands only: a room is closed, a room is reopened, or seats are broken "
                 "(for example: \"Room 204 has no power\" or \"Room 203 row 2 seat 5 is broken\").",
        summary="Not understood")


def parse_rule(text: str, rooms: list[str], courses: list[str]) -> UnderstoodRule:
    t = text.strip()
    course = next((c for c in courses if re.search(rf"\b{re.escape(c)}\b", t, re.I)), None)
    named_rooms = [r for r in rooms if re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", t, re.I)]
    m = re.search(r"(front|first|row\s*(\d+)).*\b(empty|free|vacant)\b|\b(empty|free|vacant)\b.*(front|first|row\s*(\d+))", t, re.I)
    if m and named_rooms:
        row = int(m.group(2) or m.group(6) or 1)
        return UnderstoodRule(kind="leave_row_empty", rooms=named_rooms, row=row,
                              description=f"Row {row} stays empty in {', '.join(named_rooms)}.")
    if re.search(r"diagonal", t, re.I):
        return UnderstoodRule(kind="no_diagonal", course=course,
                              description=f"{course or 'Same-course'} students may not sit diagonally next to each other.")
    m = re.search(r"(?:at most|max(?:imum)?|no more than)\s*(\d+)", t, re.I)
    if m:
        n = int(m.group(1))
        return UnderstoodRule(kind="max_per_room", rooms=named_rooms, max_students=n,
                              description=f"At most {n} students in {', '.join(named_rooms) or 'every room'}.")
    if course and named_rooms and re.search(r"\bonly\b", t, re.I):
        return UnderstoodRule(kind="only_rooms", course=course, rooms=named_rooms,
                              description=f"{course} students sit only in {', '.join(named_rooms)}.")
    if course and named_rooms and re.search(r"\b(not|never|avoid|no)\b", t, re.I):
        return UnderstoodRule(kind="avoid_room", course=course, rooms=named_rooms,
                              description=f"{course} students never sit in {', '.join(named_rooms)}.")
    return UnderstoodRule(kind="unclear", description="Not understood",
                          question="Offline mode could not read this rule. Try: \"Keep row 1 empty in Room 201\", "
                                   "\"NOC-CS01 only in rooms 201, 202\" or \"No diagonal neighbours\".")
