from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..agent import graph
from ..agent.llm import agent_status
from ..db import get_session
from ..models import AgentRun, Role, iso
from ..security import Principal, require

router = APIRouter(prefix="/api/agent", tags=["agent"])
STAFF = (Role.EXAMCELL, Role.CONTROLLER)


class RunIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    exam_date: str
    exam_session: str = Field(pattern="^(FN|AN)$")


def run_dict(r: AgentRun) -> dict:
    return {"id": r.id, "text": r.text, "exam_date": r.exam_date, "exam_session": r.exam_session,
            "status": r.status, "offline": r.offline, "change": r.change, "question": r.question,
            "steps": r.steps, "result": r.result, "plan_id": r.plan_id, "created_by": r.created_by,
            "created_at": iso(r.created_at)}


@router.get("/status")
def status(_: Principal = require(*STAFF)):
    return agent_status()


@router.post("/runs")
def create_run(body: RunIn, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    run = AgentRun(text=body.text.strip(), exam_date=body.exam_date, exam_session=body.exam_session,
                   created_by=principal.login)
    session.add(run)
    session.commit()
    session.refresh(run)
    graph.start_run(run.id, principal.login, principal.role)  # stops before "apply" to wait for staff
    session.refresh(run)
    return run_dict(run)


@router.get("/runs")
def list_runs(_: Principal = require(*STAFF), session: Session = Depends(get_session)):
    rows = session.exec(select(AgentRun).order_by(AgentRun.id.desc()).limit(20)).all()
    return [run_dict(r) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: int, _: Principal = require(*STAFF), session: Session = Depends(get_session)):
    run = session.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run_dict(run)


@router.post("/runs/{run_id}/confirm")
def confirm_run(run_id: int, wait: bool = False, principal: Principal = require(Role.EXAMCELL),
                session: Session = Depends(get_session)):
    run = session.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run.status != "awaiting_confirmation" or not graph.is_paused(run_id):
        raise HTTPException(status_code=409, detail=f"This change is {run.status.replace('_', ' ')}; "
                                                    f"it cannot be confirmed now.")
    if wait:
        graph.resume_run(run_id)
    else:
        graph.resume_in_background(run_id)
    session.expire_all()
    run = session.get(AgentRun, run_id)
    return run_dict(run)


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: int, principal: Principal = require(Role.EXAMCELL), session: Session = Depends(get_session)):
    run = session.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run.status not in ("awaiting_confirmation", "needs_clarification"):
        raise HTTPException(status_code=409, detail="Only a change that is waiting can be cancelled.")
    run.status = "cancelled"
    session.add(run)
    session.commit()
    return run_dict(run)
