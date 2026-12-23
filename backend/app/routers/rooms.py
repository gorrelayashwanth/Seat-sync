from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..db import get_session
from ..models import Role, Room
from ..security import Principal, require
from ..services import events
from ..services.planner import log_change
from ..services.rooms import capacity_summary, empty_rows_by_room, list_rooms, normalise_room, room_to_dict
from ..services.seats import suggest_grid

router = APIRouter(prefix="/api/rooms", tags=["rooms"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


class RoomIn(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=40)
    capacity: int = Field(ge=1, le=500)
    rows: int | None = Field(default=None, ge=1, le=40)
    cols: int | None = Field(default=None, ge=1, le=40)
    ground_floor: bool = False
    closed: bool = False
    broken_seats: list[list[int]] = Field(default_factory=list)


class RoomsSave(BaseModel):
    rooms: list[RoomIn]


@router.get("")
def get_rooms(_: Principal = require(*STAFF), session: Session = Depends(get_session)):
    empty = empty_rows_by_room(session)
    return [room_to_dict(r, empty.get(r.name)) for r in list_rooms(session)]


@router.get("/suggest-grid")
def get_suggestion(capacity: int, _: Principal = require(*STAFF)):
    rows, cols = suggest_grid(capacity)
    return {"rows": rows, "cols": cols}


@router.get("/summary")
def summary(exam_date: str | None = None, exam_session: str | None = None, _: Principal = require(*STAFF),
            session: Session = Depends(get_session)):
    return capacity_summary(session, exam_date, exam_session)


@router.put("")
def save_rooms(body: RoomsSave, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    """Save the whole room list shown on the Rooms page. Rooms left out are deleted."""
    try:
        cleaned = [normalise_room(r.model_dump()) for r in body.rooms]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    names = [r["name"] for r in cleaned]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise HTTPException(status_code=422, detail=f"Room names must be unique: {', '.join(sorted(dupes))}.")
    existing = {r.name: r for r in session.exec(select(Room)).all()}
    by_id = {r.id: r for r in existing.values()}
    kept_ids = set()
    changes = []
    for incoming, data in zip(body.rooms, cleaned):
        room = by_id.get(incoming.id) if incoming.id else existing.get(data["name"])
        if room is None:
            room = Room(**data)
            changes.append(f"added {data['name']} ({data['capacity']} seats)")
        else:
            before = (room.name, room.capacity, room.rows, room.cols, room.ground_floor, room.closed,
                      sorted(map(tuple, room.broken_seats or [])))
            for k, v in data.items():
                setattr(room, k, v)
            after = (room.name, room.capacity, room.rows, room.cols, room.ground_floor, room.closed,
                     sorted(map(tuple, room.broken_seats or [])))
            if before != after:
                changes.append(f"updated {room.name}")
        session.add(room)
        session.flush()
        kept_ids.add(room.id)
    for room in list(existing.values()):
        if room.id not in kept_ids:
            changes.append(f"removed {room.name}")
            session.delete(room)
    session.commit()
    if changes:
        log_change(session, principal.login, principal.role, "rooms.saved", "Rooms: " + "; ".join(changes))
    events.publish("rooms", {"changed": len(changes)})
    empty = empty_rows_by_room(session)
    return [room_to_dict(r, empty.get(r.name)) for r in list_rooms(session)]
