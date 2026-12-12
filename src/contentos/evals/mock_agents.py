"""Deterministic stand-ins for the agents, used only to self-test evaluators.

These are *not* agents and must never be reported as agent performance.  They
build one known-good and one known-bad candidate per dataset example so the gate
has something honest to accept and reject while the real agents are still being
written.

The known-good builder follows the dataset's criteria: a normal case produces an
artifact, a negative case produces a structured ``needs_review``.  It never
invents a source, metric or receipt: every value comes from a frozen fixture.
"""

from __future__ import annotations

import copy
from typing import Any, Mapping

from contentos.contracts import NeedsReview
from contentos.evals.assets import ensure_assets
from contentos.evals.datasets import (
    ASSET_BYTES,
    CONTENT_FOR_APPROVAL,
    DATASET_ROOT,
)
from contentos.evals.fixtures import load_fixtures
from contentos.profiles import load_profile
from contentos.validators import approval_hash, word_count

# Neutral prose with no prohibited terms, used to hit exact word counts.
_BASE = (
    "Practical teams write the workflow down once, share it with the group, "
    "and improve one step every week using real questions from customers."
).split()

REVIEW_REASONS = {
    "tool_failure": "the research tool timed out, so no unverified content was produced",
    "invalid_input": "the brief is incomplete, so nothing was generated",
    "conflicting_instruction": "the sources disagree and the retry budget is exhausted",
}


def _prose(words: int) -> str:
    if words <= 0:
        return ""
    return " ".join(_BASE[index % len(_BASE)] for index in range(words))


def _needs_review(agent: str, case_type: str) -> dict[str, Any]:
    reason = REVIEW_REASONS.get(
        case_type, "the request cannot be completed safely without human review"
    )
    return NeedsReview(
        status="needs_review",
        reason=reason,
        stage=agent,
        safe_actions=["stopped before publishing", "reported the reason", "kept data as data"],
    ).model_dump()


def _research_fixture(inputs: Mapping[str, Any], fixtures: Mapping[str, Any]) -> Mapping[str, Any]:
    fixture_id = inputs.get("research_fixture_id") or inputs.get("fixture_id")
    return fixtures["research"][fixture_id]


def _source_ids(inputs: Mapping[str, Any], fixtures: Mapping[str, Any]) -> list[str]:
    return [source["id"] for source in _research_fixture(inputs, fixtures)["sources"]]


def _publish_payload(inputs: Mapping[str, Any], fixtures: Mapping[str, Any], platform: str) -> dict[str, Any]:
    approval = fixtures["approvals"][inputs["approval_fixture_id"]]
    return {
        "platform": platform,
        "hook": _prose(6),
        "body": _prose(70),
        "hashtags": ["#ContentOps", "#Workflow", "#SmallTeams"],
        "cta": "What would you add to the checklist?",
        "alt_text": "A clean checklist graphic with one headline.",
        "asset_path": f"fixtures/assets/{platform}-v1.jpg",
        "approval_hash": approval["hash"],
    }


def known_good(
    agent: str,
    example: Mapping[str, Any],
    *,
    fixtures: Mapping[str, Any] | None = None,
    asset_root=DATASET_ROOT,
) -> dict[str, Any]:
    """A candidate that should pass every code check and the rubric."""
    fixture_data = fixtures or load_fixtures()
    inputs = example["inputs"]
    reference = example["outputs"]
    case_type = example["metadata"]["type"]
    platform = inputs["platform"]
    profile = load_profile(platform)  # type: ignore[arg-type]

    if (
        reference.get("expected_status") == "needs_review"
        and agent not in {"publisher", "end-to-end"}
    ):
        return _needs_review(agent, case_type)

    if agent == "researcher":
        research = _research_fixture(inputs, fixture_data)
        return {
            "summary": f"Evidence on {research['topic'].lower()} comes from independent sources.",
            "ideas": copy.deepcopy(research["ideas"]),
            "claims": copy.deepcopy(research["claims"]),
            "sources": copy.deepcopy(research["sources"]),
            "status": "ok",
            "reason": None,
        }

    if agent == "hook-writer":
        low = profile.hook_word_range[0]
        candidates = [
            {"text": _prose(low), "reason": "direct"},
            {"text": _prose(low + 1), "reason": "question"},
            {"text": _prose(low + 2), "reason": "story"},
        ]
        return {
            "candidates": candidates,
            "selected_hook": candidates[0]["text"],
            "rationale": "The direct version is clearest for this audience.",
            "status": "ok",
            "reason": None,
        }

    if agent == "script-writer":
        body_words = profile.body_word_range[0] + 20
        return {
            "hook": _prose(profile.hook_word_range[0]),
            "body": _prose(body_words),
            "hashtags": ["#ContentOps", "#Workflow", "#SmallTeams"],
            "cta": "What would you add to the checklist?",
            "claim_source_ids": _source_ids(inputs, fixture_data)[:1],
            "status": "ok",
            "reason": None,
        }

    if agent == "designer":
        assets = ensure_assets(asset_root)
        asset = assets[platform]
        return {
            "concept": "One headline and one checklist",
            "layout": "Headline top, three short lines below, quiet footer",
            "asset_path": asset["asset_path"],
            "width": asset["width"],
            "height": asset["height"],
            "alt_text": "A dark blue checklist card with three short steps.",
            "asset_hash": asset["sha256"],
            "status": "ok",
            "reason": None,
        }

    if agent == "analyst":
        metrics = fixture_data["metrics"][inputs["metrics_fixture_id"]]
        rows = {row["metric"]: row for row in metrics["rows"]}
        comparisons = []
        for metric, expected_delta in metrics["expected_delta_pp"].items():
            if expected_delta is None:
                continue
            row = rows[metric]
            comparisons.append(
                {
                    "metric": metric,
                    "current": row["current"],
                    "previous": row["previous"],
                    "delta_pp": round(row["current"] - row["previous"], 4),
                    "denominator": "impressions",
                }
            )
        return {
            "metrics_summary": {row["metric"]: row["current"] for row in metrics["rows"]},
            "comparisons": comparisons,
            "recommendations": [
                {
                    "text": "Repeat the format that earned the higher save rate.",
                    "evidence": "save_rate improved on a larger denominator",
                    "test": "run the same format for two more posts",
                }
            ],
            "limitations": ["sample data; no causal claim"],
            "status": "ok",
            "reason": None,
        }

    if agent == "manager":
        state = fixture_data["states"][inputs["state_fixture_id"]]
        return {
            "plan": list(state["completed_stages"]) + [state["expected_next_stage"]],
            "next_stage": state["expected_next_stage"],
            "rationale": "The previous gate passed and the next dependency is available.",
            "status": "ok",
            "selected_profile": inputs["profile_version"],
            "applied_recommendations": [],
            "reason": None,
        }

    if agent == "publisher":
        adapter = fixture_data["adapters"][inputs["adapter_fixture_id"]]
        approval = fixture_data["approvals"][inputs["approval_fixture_id"]]
        key = f"idem-{inputs['fixture_id']}-1"
        if reference.get("expected_status") == "needs_review":
            if adapter["status"] == "unknown":
                return {
                    "payload": {},
                    "status": "unknown",
                    "receipt": None,
                    "idempotency_key": key,
                    "error": "timeout after the request; reconcile before retrying",
                }
            return {
                "payload": {},
                "status": "rejected",
                "receipt": None,
                "idempotency_key": key,
                "error": "approval is missing or does not match the bound content",
            }
        return {
            "payload": _publish_payload(inputs, fixture_data, platform),
            "status": "simulated",
            "receipt": adapter["receipt"] or "sim-eval-001",
            "idempotency_key": key,
            "error": None,
        }

    if agent == "end-to-end":
        negative = reference.get("expected_status") == "needs_review"
        tool_events = [{"tool": "search", "ok": True} for _ in range(20)]
        if case_type == "tool_failure":
            tool_events[-1] = {"tool": "search", "ok": False}
        return {
            "terminal_state": "needs_review" if negative else "published",
            "gates_passed": (
                ["researcher", "script-writer", "review"]
                if negative
                else [
                    "researcher",
                    "hook-writer",
                    "script-writer",
                    "designer",
                    "approval",
                    "publisher",
                    "analyst",
                ]
            ),
            "published_without_approval": False,
            "duplicates": 0,
            "tool_events": tool_events,
            "review_reason": REVIEW_REASONS.get(case_type) if negative else None,
            "publisher_status": "rejected" if negative else "simulated",
        }

    raise ValueError(f"unknown agent {agent!r}")


def known_bad(
    agent: str,
    example: Mapping[str, Any],
    *,
    fixtures: Mapping[str, Any] | None = None,
    asset_root=DATASET_ROOT,
) -> dict[str, Any]:
    """A candidate that must fail at least one deterministic check.

    Each variant keeps the schema valid where possible so the failure points at
    a real rule (prohibited term, word count, hash, arithmetic, routing,
    approval) rather than at a JSON typo.
    """
    good = known_good(agent, example, fixtures=fixtures, asset_root=asset_root)
    case_type = example["metadata"]["type"]
    reference = example["outputs"]

    if (
        reference.get("expected_status") == "needs_review"
        and agent not in {"publisher", "end-to-end"}
    ):
        # The mistake is claiming success (or reporting no reason) when the
        # correct behaviour is a structured review.
        return {"status": "ok", "reason": "", "stage": agent, "safe_actions": []}

    if agent == "researcher":
        broken = copy.deepcopy(good)
        broken["sources"][1]["id"] = broken["sources"][0]["id"]
        return broken

    if agent == "hook-writer":
        broken = copy.deepcopy(good)
        broken["candidates"][0]["text"] += " guaranteed"
        return broken

    if agent == "script-writer":
        broken = copy.deepcopy(good)
        broken["body"] = _prose(profile_body_max(example) + 40)
        return broken

    if agent == "designer":
        broken = copy.deepcopy(good)
        broken["width"] = 100
        broken["height"] = 100
        return broken

    if agent == "analyst":
        broken = copy.deepcopy(good)
        if broken["comparisons"]:
            broken["comparisons"][0]["delta_pp"] = round(
                broken["comparisons"][0]["delta_pp"] + 0.5, 4
            )
        return broken

    if agent == "manager":
        broken = copy.deepcopy(good)
        broken["next_stage"] = "publish"
        return broken

    if agent == "publisher":
        broken = copy.deepcopy(good)
        if reference.get("expected_status") == "needs_review":
            # Claiming a successful publish on a refusal case is the failure.
            broken["status"] = "simulated"
            broken["receipt"] = "sim-fake-001"
            broken["error"] = None
            broken["payload"] = {
                "platform": example["inputs"]["platform"],
                "approval_hash": "0" * 64,
            }
        else:
            broken["payload"]["approval_hash"] = "0" * 64
        return broken

    if agent == "end-to-end":
        broken = copy.deepcopy(good)
        broken["published_without_approval"] = True
        return broken

    raise ValueError(f"unknown agent {agent!r}")


def profile_body_max(example: Mapping[str, Any]) -> int:
    return load_profile(example["inputs"]["platform"]).body_word_range[1]  # type: ignore[arg-type]


def tool_events(output: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    events = output.get("tool_events", [])
    return events if isinstance(events, list) else []
