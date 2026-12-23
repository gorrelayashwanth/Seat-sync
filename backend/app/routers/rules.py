from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, select

from ..agent.llm import understand_rule
from ..db import get_session
from ..models import Registration, Role, Rule, iso, utcnow
from ..rules_schema import RULE_HELP, RuleSpec
from ..security import Principal, require
from ..services.planner import log_change
from ..services.rooms import find_room, list_rooms

router = APIRouter(prefix="/api/rules", tags=["rules"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


class RuleText(BaseModel):
    text: str = Field(min_length=3, max_length=400)


class RuleEdit(BaseModel):
    spec: dict


def rule_dict(r: Rule) -> dict:
    try:
        description = RuleSpec.model_validate(r.spec).describe()
    except Exception:  # noqa: BLE001
        description = "(unreadable rule)"
    return {"id": r.id, "text": r.text, "spec": r.spec, "status": r.status, "understood_by": r.understood_by,
            "description": description, "created_by": r.created_by, "created_at": iso(r.created_at),
            "confirmed_at": iso(r.confirmed_at) if r.confirmed_at else None}


def _check_names(session: Session, spec: RuleSpec) -> None:
    for rn in spec.rooms:
        if find_room(session, rn) is None:
            raise HTTPException(status_code=422, detail=f"There is no room called \"{rn}\".")
    courses = set(session.exec(select(Registration.course_code).distinct()).all())
    for c in ([spec.course] if spec.course else []) + spec.courses:
        if courses and c not in courses:
            raise HTTPException(status_code=422, detail=f"There is no course with code \"{c}\".")


@router.get("")
def list_rules(_: Principal = require(*STAFF), session: Session = Depends(get_session)):
    return {"rules": [rule_dict(r) for r in session.exec(select(Rule).order_by(Rule.id.desc())).all()],
            "kinds": RULE_HELP}


@router.post("/understand")
def understand(body: RuleText, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    rooms = [r.name for r in list_rooms(session)]
    regs = session.exec(select(Registration)).all()
    courses = sorted({r.course_code for r in regs})
    result, offline, note = understand_rule(body.text, rooms, courses, list({r.full_name for r in regs}))
    if result.kind == "unclear":
        return {"ok": False, "question": result.question or "Please rephrase the rule.", "offline": offline,
                "note": note}
    try:
        spec = RuleSpec(kind=result.kind, course=result.course, courses=result.courses, rooms=result.rooms,
                        row=result.row, max_students=result.max_students, description=result.description)
    except ValidationError as exc:
        return {"ok": False, "question": f"The rule is missing something: {exc.errors()[0]['msg']}. Please rephrase.",
                "offline": offline, "note": note}
    try:
        _check_names(session, spec)
    except HTTPException as exc:
        return {"ok": False, "question": f"{exc.detail} Please check the name.", "offline": offline, "note": note}
    rule = Rule(text=body.text.strip(), spec=spec.model_dump(), status="pending", created_by=principal.login,
                understood_by="offline" if offline else "agent")
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return {"ok": True, "rule": rule_dict(rule), "offline": offline, "note": note}


@router.put("/{rule_id}")
def edit_rule(rule_id: int, body: RuleEdit, principal: Principal = require(Role.EXAMCELL),
              session: Session = Depends(get_session)):
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found.")
    try:
        spec = RuleSpec.model_validate({**body.spec, "description": ""})
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()[0]["msg"])
    _check_names(session, spec)
    was_confirmed = rule.status == "confirmed"
    rule.spec = spec.model_dump()
    rule.status = "pending"  # an edited rule must be confirmed again
    rule.confirmed_at = None
    session.add(rule)
    session.commit()
    if was_confirmed:
        log_change(session, principal.login, principal.role, "rule.edited",
                   f"Rule #{rule.id} edited and waiting for confirmation: {spec.describe()}")
    return rule_dict(rule)


@router.post("/{rule_id}/confirm")
def confirm_rule(rule_id: int, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found.")
    rule.status = "confirmed"
    rule.confirmed_at = utcnow()
    session.add(rule)
    session.commit()
    log_change(session, principal.login, principal.role, "rule.confirmed", f"Rule #{rule.id}: {rule_dict(rule)['description']}",
               why=rule.text)
    return rule_dict(rule)


@router.delete("/{rule_id}")
def delete_rule(rule_id: int, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found.")
    description = rule_dict(rule)["description"]
    was = rule.status
    session.delete(rule)
    session.commit()
    if was == "confirmed":
        log_change(session, principal.login, principal.role, "rule.removed", f"Rule #{rule_id} removed: {description}")
    return {"ok": True}
