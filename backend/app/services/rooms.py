"""Room changes used by the Rooms page and by the agent."""
from collections import defaultdict

from sqlmodel import Session, select

from ..models import Registration, Room, Rule
from ..rules_schema import RuleSpec
from .seats import natural_key, room_seats, suggest_grid


def room_to_dict(room: Room, empty_rows: set[int] | None = None) -> dict:
    usable = len(room_seats(room, empty_rows))
    return {"id": room.id, "name": room.name, "capacity": room.capacity, "rows": room.rows, "cols": room.cols,
            "ground_floor": room.ground_floor, "closed": room.closed,
            "broken_seats": [list(map(int, b)) for b in (room.broken_seats or [])], "usable_seats": usable}


def empty_rows_by_room(session: Session) -> dict[str, set[int]]:
    out = defaultdict(set)
    for rule in session.exec(select(Rule).where(Rule.status == "confirmed")).all():
        spec = RuleSpec.model_validate(rule.spec)
        if spec.kind == "leave_row_empty":
            for rn in spec.rooms:
                out[rn].add(spec.row)
    return out


def list_rooms(session: Session) -> list[Room]:
    return sorted(session.exec(select(Room)).all(), key=lambda r: natural_key(r.name))


def find_room(session: Session, name: str) -> Room | None:
    name = name.strip()
    room = session.exec(select(Room).where(Room.name == name)).first()
    if room is None:
        for r in session.exec(select(Room)).all():
            if r.name.lower() == name.lower():
                return r
    return room


def capacity_summary(session: Session, exam_date: str | None, exam_session: str | None) -> dict:
    rooms = list_rooms(session)
    empty = empty_rows_by_room(session)
    usable = sum(len(room_seats(r, empty.get(r.name))) for r in rooms)
    ground = sum(len(room_seats(r, empty.get(r.name))) for r in rooms if r.ground_floor)
    stmt = select(Registration).where(Registration.status == "confirmed")
    if exam_date:
        stmt = stmt.where(Registration.exam_date == exam_date)
    if exam_session:
        stmt = stmt.where(Registration.exam_session == exam_session)
    regs = session.exec(stmt).all()
    accessible = sum(1 for r in regs if r.needs_accessible_seat)
    return {"usable_seats": usable, "registered": len(regs), "difference": usable - len(regs),
            "accessible_needed": accessible, "ground_floor_seats": ground,
            "open_rooms": sum(1 for r in rooms if not r.closed), "rooms": len(rooms)}


def normalise_room(data: dict) -> dict:
    capacity = int(data["capacity"])
    rows, cols = int(data.get("rows") or 0), int(data.get("cols") or 0)
    if rows <= 0 or cols <= 0:
        rows, cols = suggest_grid(capacity)
    if rows * cols < capacity:
        raise ValueError(f"Room {data['name']}: {rows} x {cols} has fewer seats than the capacity {capacity}.")
    broken = []
    for b in data.get("broken_seats") or []:
        r, c = int(b[0]), int(b[1])
        if 1 <= r <= rows and 1 <= c <= cols and [r, c] not in broken:
            broken.append([r, c])
    return {"name": str(data["name"]).strip(), "capacity": capacity, "rows": rows, "cols": cols,
            "ground_floor": bool(data.get("ground_floor", False)), "closed": bool(data.get("closed", False)),
            "broken_seats": broken}
