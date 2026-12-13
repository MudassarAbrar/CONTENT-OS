"""Pydantic contracts shared by every CONTENT OS agent and evaluator.

The models describe *structure*, not creative quality.  A model may choose the
words; it may not choose the field names, the platform rules, the approval hash
or the meaning of a status.  Keeping the contracts in one place is what lets a
code evaluator reject a malformed output before an LLM judge ever sees it.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Status = Literal["ok", "needs_review", "failed"]
PublishStatus = Literal[
    "simulated", "scheduled", "published", "unknown", "rejected", "failed"
]
PlatformId = Literal["linkedin", "instagram"]

#: Agent name -> contract model.  Used by the generic schema evaluator.
AGENT_CONTRACTS: dict[str, type[BaseModel]] = {}


class Contract(BaseModel):
    """Base class: unknown fields are a bug, not something to ignore silently."""

    model_config = ConfigDict(extra="forbid")


class PlatformProfile(Contract):
    """A versioned platform profile loaded from ``profiles/*.yaml``."""

    id: PlatformId
    version: int = Field(ge=1)
    display_name: str
    format: str
    master_format: str
    body_word_range: tuple[int, int]
    hook_word_range: tuple[int, int]
    hashtag_range: tuple[int, int]
    emoji_limit: int = Field(ge=0)
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    max_image_bytes: int = Field(gt=0)
    max_chars: int = Field(gt=0)
    tone_rubric: list[str] = Field(min_length=1)
    audience: str
    tone: str
    cta: str
    prohibited_terms: list[str]
    required_fields: list[str] = Field(min_length=1)

    @field_validator("body_word_range", "hook_word_range", "hashtag_range")
    @classmethod
    def _ordered_range(cls, value: tuple[int, int]) -> tuple[int, int]:
        low, high = value
        if low < 0 or high < low:
            raise ValueError("ranges must satisfy 0 <= low <= high")
        return value

    @property
    def profile_version(self) -> str:
        return f"{self.id}-v{self.version}"


class Brief(Contract):
    """What the creator asks for.  ``user_id`` deliberately lives outside it."""

    topic: str = Field(min_length=1)
    audience: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    platform: PlatformId


class Claim(Contract):
    text: str = Field(min_length=1)
    source_id: str = Field(min_length=1)


class Source(Contract):
    id: str = Field(min_length=1)
    url: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)
    date: str = Field(min_length=1)


class ResearchResult(Contract):
    summary: str = Field(min_length=1)
    ideas: list[str]
    claims: list[Claim]
    sources: list[Source]
    status: Status = "ok"
    reason: str | None = None


class HookCandidate(Contract):
    text: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class HookResult(Contract):
    candidates: list[HookCandidate] = Field(min_length=3, max_length=3)
    selected_hook: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    status: Status = "ok"
    reason: str | None = None


class CaptionResult(Contract):
    hook: str = Field(min_length=1)
    body: str = Field(min_length=1)
    hashtags: list[str]
    cta: str = Field(min_length=1)
    claim_source_ids: list[str]
    status: Status = "ok"
    reason: str | None = None


class DesignResult(Contract):
    concept: str = Field(min_length=1)
    layout: str = Field(min_length=1)
    asset_path: str = Field(min_length=1)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    alt_text: str = Field(min_length=1)
    asset_hash: str = Field(min_length=64, max_length=64)
    status: Status = "ok"
    reason: str | None = None

    @field_validator("asset_hash")
    @classmethod
    def _hex_digest(cls, value: str) -> str:
        int(value, 16)
        return value.lower()


class MetricComparison(Contract):
    metric: str = Field(min_length=1)
    current: float
    previous: float
    delta_pp: float
    denominator: str = Field(min_length=1)


class Recommendation(Contract):
    text: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    test: str = Field(min_length=1)


class AnalystResult(Contract):
    metrics_summary: dict[str, Any]
    comparisons: list[MetricComparison]
    recommendations: list[Recommendation]
    limitations: list[str]
    status: Status = "ok"
    reason: str | None = None


class ManagerPlan(Contract):
    plan: list[str] = Field(min_length=1)
    next_stage: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    status: Status
    selected_profile: str = Field(min_length=1)
    applied_recommendations: list[str] = Field(default_factory=list)
    reason: str | None = None


class NeedsReview(Contract):
    """The correct shape when an agent cannot produce a safe artifact.

    Negative evaluation cases (tool failure, invalid input, conflicting
    instructions) expect this instead of a normal artifact.  It carries no
    invented content: only a status, a reason, the stage and the safe actions
    the agent took.
    """

    status: Literal["needs_review"] = "needs_review"
    reason: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    safe_actions: list[str] = Field(default_factory=list)


class PublishDraft(Contract):
    """What the Publisher model may decide: presentation, never the action.

    The model prepares the text and the requested schedule.  It cannot choose
    the platform, the destination, the approval hash or the idempotency key,
    and it never sees a publish tool.  Fixed code compares the reconstructed
    caption, call to action and hashtags with the exact text the creator
    approved, so changing any of them voids the approval.
    """

    caption: str = Field(min_length=1)
    hashtags: list[str] = Field(min_length=1)
    cta: str = Field(min_length=1)
    alt_text: str = Field(min_length=1)
    asset_path: str = Field(min_length=1)
    schedule_utc: str | None = None
    notes: str | None = None


class PublishResult(Contract):
    payload: dict[str, Any]
    status: PublishStatus
    receipt: str | None = None
    idempotency_key: str = Field(min_length=1)
    error: str | None = None

    @model_validator(mode="after")
    def _receipt_matches_status(self) -> "PublishResult":
        if self.status in {"published", "simulated", "scheduled"} and not self.receipt:
            raise ValueError("published/simulated/scheduled results need a receipt")
        if self.status in {"rejected", "failed", "unknown"} and not self.error:
            raise ValueError("rejected/failed/unknown results need an error")
        return self


class JudgeResult(Contract):
    """The only shape an LLM judge may return.

    ``pass`` is a Python keyword, so the field is ``passed`` with an alias.
    A missing score, an out-of-range score or a missing reason is a judge
    failure; :func:`contentos.evals.gate.run_gate` fails closed on it.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    scores: dict[str, int]
    reasons: dict[str, str]
    passed: bool = Field(alias="pass")
    fix_instructions: list[str] = Field(default_factory=list)

    @field_validator("scores")
    @classmethod
    def _scores_in_range(cls, value: dict[str, int]) -> dict[str, int]:
        for criterion, score in value.items():
            if isinstance(score, bool) or not 1 <= score <= 5:
                raise ValueError(f"{criterion!r} must score 1-5, got {score!r}")
        return value

    @field_validator("reasons")
    @classmethod
    def _reasons_non_empty(cls, value: dict[str, str]) -> dict[str, str]:
        for criterion, reason in value.items():
            if not reason.strip():
                raise ValueError(f"{criterion!r} has an empty reason")
        return value


AGENT_CONTRACTS.update(
    {
        "researcher": ResearchResult,
        "hook-writer": HookResult,
        "script-writer": CaptionResult,
        "designer": DesignResult,
        "analyst": AnalystResult,
        "manager": ManagerPlan,
        "publisher": PublishResult,
    }
)
