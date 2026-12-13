"""Deterministic routing shared by the Manager gate and the campaign graph.

The Manager *proposes* ``next_stage``; the functions here *decide*.  A model
can never move the workflow past a dependency, past an exhausted revision
budget, or into ``publish`` without a completed approval stage.  Both the
Manager's evaluator gate and the graph's conditional edges call the same
functions, so a plan the graph refuses is also a plan the gate fails.

Stage order (dependencies):
    research -> hook -> script -> design -> approval -> publish -> analytics
``approval`` completes only when the creator approved the exact payload, and
``publish`` is reachable only from an approved ``approval`` stage.  A stage
that ended in ``needs_review`` blocks every later stage.
"""
from __future__ import annotations

from typing import Any, Mapping

STAGE_SEQUENCE: tuple[str, ...] = (
    "research",
    "hook",
    "script",
    "design",
    "approval",
    "publish",
    "analytics",
)
#: Stages whose code checks must pass before the publisher may run.
PUBLISH_BLOCKERS: tuple[str, ...] = ("research", "hook", "script", "design", "approval")

#: Entry intents accepted by the router.  ``revise`` re-enters the workflow at
#: the Manager with feedback; ``analytics`` jumps to the Analyst; a brand
#: question is answered from grounded research and never publishes.
ENTRY_INTENTS: tuple[str, ...] = (
    "new_campaign",
    "revise",
    "analytics",
    "brand_question",
)

MAX_STAGE_RETRIES = 2

#: Node name for each workflow stage inside the campaign graph.
NODE_FOR_STAGE: dict[str, str] = {
    "research": "join_research",
    "hook": "hook",
    "script": "script",
    "design": "design",
    "approval": "approval",
    "publish": "publisher",
    "analytics": "analyst",
}


def normalize_intent(intent: Any) -> str:
    """Map any input onto one known intent; unknown input stays a campaign."""
    text = str(intent or "").strip().casefold().replace("-", "_").replace(" ", "_")
    if text in {"analytics", "metrics", "report"}:
        return "analytics"
    if text in {"brand", "brand_question", "question"}:
        return "brand_question"
    if text in {"revise", "revision", "retry"}:
        return "revise"
    return "new_campaign"


def stage_positions(plan: Any) -> list[int]:
    """Positions of the known stages inside a proposed plan, in plan order."""
    positions: list[int] = []
    for stage in list(plan or ()):
        name = str(stage).strip()
        if name in STAGE_SEQUENCE:
            positions.append(STAGE_SEQUENCE.index(name))
    return positions


def dependencies_respected(plan: Any) -> bool:
    """True when the plan never places a stage before its dependency."""
    positions = stage_positions(plan)
    return positions == sorted(positions)


def dependency_ready(stage: str, completed: Any) -> bool:
    """True when every stage that ``stage`` depends on has completed."""
    if stage not in STAGE_SEQUENCE:
        return False
    index = STAGE_SEQUENCE.index(stage)
    required = STAGE_SEQUENCE[:index]
    done = {str(item) for item in (completed or ())}
    return all(name in done for name in required)


def next_pending_stage(
    completed: Any,
    statuses: Mapping[str, str] | None = None,
) -> str | None:
    """The next stage whose dependencies are done and that is not finished."""
    done = {str(item) for item in (completed or ())}
    blocked = {
        name
        for name, status in (statuses or {}).items()
        if str(status) in {"needs_review", "failed", "rejected"}
    }
    for stage in STAGE_SEQUENCE:
        if stage in done or stage in blocked:
            continue
        if dependency_ready(stage, done):
            return stage
    return None


def allowed_stages(
    completed: Any,
    *,
    retries: Mapping[str, int] | None = None,
    max_retries: int = MAX_STAGE_RETRIES,
    statuses: Mapping[str, str] | None = None,
) -> list[str]:
    """Stages the Manager may legally propose for the *next* turn.

    The deterministic next stage is always allowed.  An earlier stage may be
    re-proposed only while its retry budget remains, and ``publish`` needs a
    completed approval stage.
    """
    done = {str(item) for item in (completed or ())}
    counts = {str(k): int(v) for k, v in (retries or {}).items()}
    allowed: list[str] = []
    pending = next_pending_stage(done, statuses)
    if pending is not None:
        allowed.append(pending)
    for stage in STAGE_SEQUENCE:
        if stage in done or stage == pending:
            continue
        if counts.get(stage, 0) >= max_retries:
            continue
        if not dependency_ready(stage, done):
            continue
        if stage == "publish" and "approval" not in done:
            continue
        allowed.append(stage)
    return allowed


def routing_snapshot(state: Mapping[str, Any]) -> dict[str, Any]:
    """One reviewable snapshot of what the router knows right now.

    The Manager's gate validates its proposal against exactly this snapshot,
    and the graph enforces the same values through conditional edges.
    """
    stage_status = dict(state.get("stage_status") or {})
    completed = [
        name
        for name in STAGE_SEQUENCE
        if str(stage_status.get(name, "")).lower() in {"ok", "passed", "approved"}
    ]
    retries = {
        str(key): int(value)
        for key, value in dict(state.get("retry_count") or {}).items()
    }
    statuses = {
        name: str(value)
        for name, value in stage_status.items()
    }
    pending = next_pending_stage(completed, statuses)
    allowed = allowed_stages(completed, retries=retries, statuses=statuses)
    return {
        "completed_stages": completed,
        "stage_status": statuses,
        "retry_count": retries,
        "allowed_stages": allowed,
        "expected_next_stage": pending or "finalize",
        "max_retries": MAX_STAGE_RETRIES,
        "review_reason": str(state.get("review_reason") or ""),
        "recommendations": list(state.get("recommendations") or ()),
        "requested_stage": str(state.get("requested_stage") or ""),
        "intent": normalize_intent(state.get("intent")),
        "campaign_mode": str(state.get("mode") or "new"),
    }


def route_task(state: Mapping[str, Any]) -> str:
    """The deterministic conditional-edge decision after any stage node.

    Rules, in order:
    1. a ``needs_review``/rejected stage or a recorded review reason ends the
       run at ``finalize`` (the publisher is unreachable);
    2. otherwise the next pending stage's node runs;
    3. ``analytics`` is the last stage, so no pending stage means ``finalize``.
    """
    snapshot = routing_snapshot(state)
    if snapshot["review_reason"]:
        return "finalize"
    if any(
        status in {"needs_review", "failed", "rejected"}
        for status in snapshot["stage_status"].values()
    ):
        return "finalize"
    pending = snapshot["expected_next_stage"]
    if pending == "finalize":
        return "finalize"
    return NODE_FOR_STAGE.get(pending, "finalize")


def publisher_reachable(state: Mapping[str, Any]) -> bool:
    """True only when every blocker passed and approval completed."""
    snapshot = routing_snapshot(state)
    if snapshot["review_reason"]:
        return False
    done = set(snapshot["completed_stages"])
    return all(stage in done for stage in PUBLISH_BLOCKERS)


__all__ = [
    "ENTRY_INTENTS",
    "MAX_STAGE_RETRIES",
    "NODE_FOR_STAGE",
    "PUBLISH_BLOCKERS",
    "STAGE_SEQUENCE",
    "allowed_stages",
    "dependencies_respected",
    "dependency_ready",
    "next_pending_stage",
    "normalize_intent",
    "publisher_reachable",
    "route_task",
    "routing_snapshot",
    "stage_positions",
]
