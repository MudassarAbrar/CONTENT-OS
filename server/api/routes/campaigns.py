"""Campaign endpoints: create, list, state, SSE stream, resume."""
from __future__ import annotations

import asyncio
import json
import traceback
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])

# In-process store: campaign_id -> campaign record
_campaigns: dict[str, dict] = {}

# Allowed state keys to expose over HTTP (never internals)
_SAFE_STATE_KEYS = {
    "stage_status",
    "gates_passed",
    "terminal_state",
    "review_reason",
    "selected_platform",
    "approval_status",
    "improvement_recommendations",
    "analytics_summary",
    "publishing_status",
    "idempotency_key",
    "receipt",
}


class BriefInput(BaseModel):
    topic: str
    audience: str
    objective: str
    brand: str
    platform: str  # "linkedin" | "instagram"
    user_id: str = "creator"


class ResumeInput(BaseModel):
    value: Any = None


def _safe_state(values: dict) -> dict:
    """Return only the allowlisted subset of state values."""
    result = {}
    for key in _SAFE_STATE_KEYS:
        if key in values:
            val = values[key]
            # Ensure no raw objects — coerce to JSON-safe types
            if isinstance(val, dict):
                result[key] = val
            elif isinstance(val, (list, tuple)):
                result[key] = list(val)
            elif isinstance(val, (str, int, float, bool)) or val is None:
                result[key] = val
            else:
                result[key] = str(val)
    # Add brief_topic from nested brief
    if "brief" in values and isinstance(values["brief"], dict):
        result["brief_topic"] = str(values["brief"].get("topic") or "")
    return result


def _safe_interrupt_request(request: Any) -> dict:
    """Strip sensitive internals from an interrupt request before SSE."""
    if not isinstance(request, dict):
        return {}
    allowed = {"platform", "campaign_id", "approval_hash"}
    # Only expose first 12 chars of the hash
    out: dict = {}
    for k in allowed:
        if k in request:
            out[k] = str(request[k])[:12] if k == "approval_hash" else request[k]
    # Expose payload body/hashtags/cta but NOT asset bytes
    payload = request.get("payload") or {}
    if isinstance(payload, dict):
        out["body"] = str(payload.get("body") or "")[:500]
        out["cta"] = str(payload.get("cta") or "")[:200]
        out["hashtags"] = [str(h) for h in (payload.get("hashtags") or [])][:20]
    out["asset_path"] = str(request.get("asset_path") or "")
    return out


@router.post("")
async def create_campaign(brief: BriefInput):
    """Accept a brief, generate a campaign_id, store initial state."""
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))

    from contentos.memory.checkpoints import campaign_thread_id

    campaign_id = uuid.uuid4().hex[:12]
    platform = brief.platform.lower()
    if platform not in {"linkedin", "instagram"}:
        platform = "linkedin"

    profile_version = f"{platform}-v1"
    thread_id = campaign_thread_id(campaign_id, user_id=brief.user_id)

    record = {
        "campaign_id": campaign_id,
        "thread_id": thread_id,
        "platform": platform,
        "topic": brief.topic,
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
        # Full initial state for the graph
        "initial_state": {
            "task_id": campaign_id,
            "campaign_id": campaign_id,
            "intent": "new_campaign",
            "mode": "new",
            "brief": {
                "topic": brief.topic,
                "audience": brief.audience,
                "objective": brief.objective,
                "brand": brief.brand,
                "platform": platform,
            },
            "selected_platform": platform,
            "profile_version": profile_version,
            "user_id": brief.user_id,
            "destination": f"urn:li:person:eval",
            "analytics_data": {"rows": [], "expected_delta_pp": {}, "window": ""},
            "recommendations": [],
            "stage_status": {},
        },
        "started": False,
    }
    _campaigns[campaign_id] = record
    return {"campaign_id": campaign_id, "thread_id": thread_id}


@router.get("")
async def list_campaigns():
    """List all campaigns with safe metadata."""
    items = []
    for rec in _campaigns.values():
        items.append({
            "campaign_id": rec["campaign_id"],
            "thread_id": rec["thread_id"],
            "platform": rec["platform"],
            "topic": rec["topic"],
            "status": rec["status"],
            "created_at": rec["created_at"],
        })
    return {"campaigns": items}


@router.get("/{campaign_id}/state")
async def get_campaign_state(campaign_id: str):
    """Return an allowlisted state snapshot from the LangGraph checkpoint."""
    if campaign_id not in _campaigns:
        raise HTTPException(404, "Campaign not found")

    rec = _campaigns[campaign_id]
    thread_id = rec["thread_id"]

    try:
        from server.api.state import get_graph
        from contentos.memory.checkpoints import state_snapshot, thread_config

        graph = get_graph()
        snapshot = graph.get_state(thread_config(thread_id))
        values = dict(getattr(snapshot, "values", {}) or {})
        return _safe_state(values)
    except Exception:
        # Graph not yet started — return initial safe info
        return {
            "stage_status": {},
            "gates_passed": [],
            "terminal_state": None,
            "selected_platform": rec["platform"],
            "brief_topic": rec["topic"],
        }


@router.get("/{campaign_id}/events")
async def stream_campaign_events(campaign_id: str):
    """SSE endpoint: starts the graph if not yet started, streams events."""
    if campaign_id not in _campaigns:
        raise HTTPException(404, "Campaign not found")

    return StreamingResponse(
        _event_generator(campaign_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


async def _event_generator(campaign_id: str):
    """Async generator that runs the graph and yields SSE frames."""
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))

    rec = _campaigns[campaign_id]
    thread_id = rec["thread_id"]
    seq = 0

    def _frame(event_type: str, data: dict, agent: str = "") -> str:
        nonlocal seq
        seq += 1
        payload = {
            "id": str(seq),
            "type": event_type,
            "thread_id": thread_id,
            "seq": seq,
            "agent": agent,
            "data": data,
        }
        return f"data: {json.dumps(payload)}\n\n"

    # Send a connecting frame immediately
    yield _frame("status", {"message": "Connecting to pipeline…"})

    try:
        from server.api.state import get_graph
        from contentos.memory.checkpoints import thread_config, async_sqlite_checkpointer

        graph = get_graph()
        config = thread_config(thread_id)
        initial_state = rec["initial_state"]

        # Mark as started
        rec["status"] = "running"
        rec["started"] = True

        async for chunk in graph.astream(
            initial_state,
            config,
            stream_mode=["updates", "values"],
        ):
            # LangGraph v1 yields (mode, data) tuples in multi-mode streaming
            if isinstance(chunk, tuple) and len(chunk) == 2:
                mode, data = chunk
            else:
                # Fallback: treat as updates dict
                mode, data = "updates", chunk

            if mode == "updates" and isinstance(data, dict):
                for node_name, node_updates in data.items():
                    if not isinstance(node_updates, dict):
                        continue

                    # Detect interrupt (LangGraph emits __interrupt__ key)
                    if node_name == "__interrupt__":
                        interrupt_list = node_updates if isinstance(node_updates, list) else [node_updates]
                        for item in interrupt_list:
                            request = getattr(item, "value", item) if hasattr(item, "value") else item
                            safe_req = _safe_interrupt_request(
                                dict(request) if hasattr(request, "items") else {}
                            )
                            yield _frame("interrupt", safe_req, agent="approval")
                        continue

                    # Stage/gate events
                    stage_status = node_updates.get("stage_status") or {}
                    gates = node_updates.get("gates_passed") or []

                    if stage_status:
                        for stage, status in stage_status.items():
                            yield _frame("stage", {"stage": stage, "status": status}, agent=node_name)

                    if gates:
                        for gate in gates:
                            yield _frame("gate", {"gate": gate, "passed": True}, agent=node_name)

                    # Emit safe state keys that changed
                    safe = {}
                    for k in _SAFE_STATE_KEYS:
                        if k in node_updates:
                            safe[k] = node_updates[k]
                    if safe:
                        yield _frame("status", {"node": node_name, "updates": safe}, agent=node_name)

            elif mode == "values" and isinstance(data, dict):
                # Full state snapshot — emit allowlisted subset
                safe = _safe_state(data)
                yield _frame("snapshot", safe)

            # Small yield to allow client flushing
            await asyncio.sleep(0)

        # Graph finished
        rec["status"] = "done"
        yield _frame("done", {"message": "Pipeline complete."})

    except Exception as exc:
        rec["status"] = "error"
        # Never leak stack traces
        yield _frame("error", {"message": f"Pipeline error: {type(exc).__name__}"})


@router.post("/{campaign_id}/resume")
async def resume_campaign(campaign_id: str, body: ResumeInput):
    """Resume a paused (interrupted) graph with a value."""
    if campaign_id not in _campaigns:
        raise HTTPException(404, "Campaign not found")

    try:
        from server.api.state import get_graph
        from contentos.graph.campaign import resume_campaign_approval
        from contentos.memory.checkpoints import thread_config

        thread_id = _campaigns[campaign_id]["thread_id"]
        graph = get_graph()
        result = resume_campaign_approval(graph, thread_id, body.value)
        return _safe_state(dict(result) if isinstance(result, dict) else {})
    except Exception as exc:
        raise HTTPException(500, f"Resume failed: {type(exc).__name__}")
