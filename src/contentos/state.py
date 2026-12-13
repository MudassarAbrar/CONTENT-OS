"""LangGraph campaign state and its reducers.

The graph, not a model, owns transitions.  Fields are listed with the agent that
writes them and the agents that read them so a reviewer can see the data flow.

Writers -> readers
------------------
task_id                 runtime -> everyone
brief / audience / objective / brand_guidelines
                        Manager -> everyone
selected_platform / profile_version / platform_constraints
                        Manager -> everyone
research_results / source_references
                        Researcher -> Hook, Script, Designer, Analyst
hook_candidates / selected_hook
                        Hook Writer -> Script, Manager
generated_content / hashtags / cta
                        Script Writer -> Designer, Publisher, Analyst
visual_assets / dimensions / asset_hash
                        Designer -> Publisher, Manager
evaluation_scores / validation_errors / retry_count
                        every gate -> Manager
approval_status / approved_hash / approved_at
                        runtime approval -> Publisher, Manager
publishing_status / idempotency_key / receipt
                        Publisher -> Analyst, Manager
analytics_data / improvement_recommendations
                        Analyst -> Manager (next campaign)
messages                every node (append-only)
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


def merge_retry_counts(
    left: dict[str, int] | None, right: dict[str, int] | None
) -> dict[str, int]:
    """Merge per-stage retry counters; the right side wins for shared keys."""
    return {**(left or {}), **(right or {})}


def append_unique(
    left: list[str] | None, right: list[str] | None
) -> list[str]:
    """Append values without duplicates, preserving first-seen order."""
    merged = list(left or [])
    for value in right or []:
        if value not in merged:
            merged.append(value)
    return merged


class CampaignState(TypedDict, total=False):
    task_id: str
    brief: dict[str, Any]
    audience: str
    objective: str
    brand_guidelines: dict[str, Any]
    selected_platform: str
    profile_version: str
    platform_constraints: dict[str, Any]
    research_results: Annotated[list[dict[str, Any]], operator.add]
    source_references: Annotated[list[dict[str, Any]], operator.add]
    hook_candidates: Annotated[list[dict[str, Any]], operator.add]
    selected_hook: str
    generated_content: dict[str, Any]
    hashtags: list[str]
    cta: str
    visual_assets: Annotated[list[dict[str, Any]], operator.add]
    dimensions: dict[str, int]
    asset_hash: str
    evaluation_scores: Annotated[list[dict[str, Any]], operator.add]
    validation_errors: Annotated[list[dict[str, Any]], operator.add]
    retry_count: Annotated[dict[str, int], merge_retry_counts]
    approval_status: str
    approved_hash: str
    approved_at: str
    publishing_status: str
    idempotency_key: str
    receipt: str | None
    analytics_data: dict[str, Any]
    improvement_recommendations: Annotated[list[str], append_unique]
    messages: Annotated[list[Any], add_messages]
    # -- B16 campaign-graph fields ------------------------------------------
    # intent / mode / requested_stage / feedback      runtime -> router, Manager
    # plan / next_stage / plan_changes                 Manager -> everyone
    # research_questions / research_artifact          Researcher shards -> Hook,
    #                                                 Script, Designer, Analyst
    # stage_status / gates_passed                     every stage -> router
    # routing_corrections                             router -> audit trail
    # approval_request / approval_decision            approval node -> runtime
    # terminal_state / publisher_status / duplicates  finalize -> report
    # tool_events                                     every stage -> eval gate
    intent: str
    mode: str
    requested_stage: str
    feedback: str
    brand_question: str
    shard: str
    research_question: str
    user_id: str
    destination: str
    plan: list[str]
    next_stage: str
    selected_profile: str
    applied_recommendations: Annotated[list[str], append_unique]
    plan_changes: Annotated[list[dict[str, Any]], operator.add]
    routing_corrections: Annotated[list[dict[str, Any]], operator.add]
    research_questions: list[str]
    research_artifact: dict[str, Any]
    brand_answer: dict[str, Any]
    stage_status: dict[str, str]
    gates_passed: Annotated[list[str], append_unique]
    tool_events: Annotated[list[dict[str, Any]], operator.add]
    approval_request: dict[str, Any]
    approval_status_note: str
    analytics_summary: dict[str, Any]
    terminal_state: str
    review_reason: str
    publisher_status: str
    published_without_approval: bool
    duplicates: int
    adapter_calls: int
    recommendations: list[str]
