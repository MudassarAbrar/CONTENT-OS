"""Approval decision endpoint."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Any

router = APIRouter(prefix="/api/campaigns", tags=["approvals"])


class ApprovalDecision(BaseModel):
    action: str  # "approve" | "edit" | "reject"
    reason: str = ""


@router.post("/{campaign_id}/decision")
async def approve_campaign(campaign_id: str, decision: ApprovalDecision):
    from server.api.routes.campaigns import _campaigns
    from server.api.state import get_graph
    from contentos.graph.campaign import resume_campaign_approval

    if campaign_id not in _campaigns:
        raise HTTPException(404, "Campaign not found")

    if decision.action not in {"approve", "edit", "reject"}:
        raise HTTPException(400, "action must be approve, edit, or reject")

    thread_id = _campaigns[campaign_id]["thread_id"]
    graph = get_graph()

    try:
        result = resume_campaign_approval(
            graph,
            thread_id,
            {
                "action": decision.action,
                "reason": decision.reason,
            },
        )
        terminal = result.get("terminal_state") if isinstance(result, dict) else None
        return {"ok": True, "terminal_state": terminal}
    except Exception as exc:
        raise HTTPException(500, f"Decision failed: {type(exc).__name__}")
