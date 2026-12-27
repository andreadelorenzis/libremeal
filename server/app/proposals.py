"""Changes proposed by MCP clients (mcp_server.py), approved or rejected by the user in the app.

An MCP write tool only computes a preview and saves it here as pending: nothing in the diary changes. The app lists
the pending proposals in the Log page; approving one applies exactly the frozen arguments the preview showed.
The decision goes through the app's own authentication (require_dashboard): no MCP tool can approve.
At most MAX_PENDING proposals wait at the same time, so a client stuck in a loop cannot pile them up.
"""
import json
import traceback

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import Session, select

from .db import get_session
from .deps import require_dashboard
from .errors import NotFound, ServiceError
from .i18n import tr
from .models import Proposal, utcnow
from .timeutil import iso

MAX_PENDING = 20
router = APIRouter(prefix="/api/proposals")


def public(p: Proposal) -> dict:
    extra = {"first_day": min(m["day"] for m in json.loads(p.args)["meals"])} if p.tool == "save_meal_plan" else {}
    return {**extra, "id": p.id, "tool": p.tool, "title": p.title, "details": json.loads(p.details or "[]"), "status": p.status,
            "result": json.loads(p.result) if p.result else None, "created_at": iso(p.created_at),
            "decided_at": iso(p.decided_at)}


def create(session: Session, name: str, arguments: dict) -> dict:
    """Validates the arguments, computes the preview (no writes) and saves the pending proposal."""
    from .mcp_tools import TOOLS, ToolError
    tool = TOOLS.get(name)
    if tool is None or tool.kind != "write":
        raise ToolError(f"Unknown write tool '{name}'")
    pending = session.exec(select(func.count()).select_from(Proposal).where(Proposal.status == "pending")).one()
    if pending >= MAX_PENDING:
        raise ToolError(f"{MAX_PENDING} proposals are already waiting: ask the user to approve or reject them in "
                        "LibreMeal first")
    pv = tool.preview(session, tool.validate(arguments))
    p = Proposal(tool=name, args=json.dumps(jsonable_encoder(pv.frozen), ensure_ascii=False), title=pv.title,
                 details=json.dumps(pv.details, ensure_ascii=False))
    session.add(p)
    session.commit()
    session.refresh(p)
    return {"proposal_id": p.id, "status": "pending", "title": pv.title, "details": pv.details,
            "note": "Saved as a proposal: nothing is logged yet. The user approves or rejects it in LibreMeal "
                    "(Log page; a meal plan in the Plan page)."}


def list_proposals(session: Session, pending_only: bool = True) -> list[dict]:
    q = select(Proposal).order_by(Proposal.id.desc())
    q = q.where(Proposal.status == "pending") if pending_only else q.limit(30)
    return [public(p) for p in session.exec(q).all()]


def decide(session: Session, proposal_id: int, approve: bool) -> dict:
    from .mcp_tools import TOOLS
    p = session.get(Proposal, proposal_id)
    if p is None:
        raise NotFound(tr("Proposal not found", "Proposta non trovata"))
    if p.status != "pending":
        raise ServiceError(tr(f"Proposal already {p.status}", f"Proposta già {p.status}"))
    p.decided_at = utcnow()
    if not approve:
        p.status = "rejected"
    else:
        try:
            result = TOOLS[p.tool].apply(session, json.loads(p.args))
            p.status, p.result = "approved", json.dumps(jsonable_encoder(result), ensure_ascii=False)
        except Exception as e:                    # e.g. the meal was deleted in the meantime
            session.rollback()
            p = session.get(Proposal, proposal_id)
            p.decided_at = utcnow()
            detail = getattr(e, "detail", None) or str(e)
            if not isinstance(e, ServiceError):
                traceback.print_exc()
            p.status, p.result = "failed", json.dumps({"error": detail}, ensure_ascii=False)
    session.add(p)
    session.commit()
    session.refresh(p)
    return public(p)


class DecideIn(BaseModel):
    approve: bool


@router.get("")
def get_proposals(all: bool = False, session: Session = Depends(get_session)):
    return {"proposals": list_proposals(session, pending_only=not all)}


@router.post("/{proposal_id}", dependencies=[Depends(require_dashboard)])
def post_decision(proposal_id: int, payload: DecideIn, session: Session = Depends(get_session)):
    return decide(session, proposal_id, payload.approve)
