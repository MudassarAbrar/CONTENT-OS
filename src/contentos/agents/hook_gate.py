"""The Hook Writer gate: deterministic checks first, then a separate judge.

The B11 contract is narrower than the researcher gate:

* ``validate_hook`` checks the schema, exactly three candidates, distinct
  wording, the platform word range, an exact selection and banned terms;
* only the *selected* hook is judged, for relevance, clarity and tone, each at
  least 4;
* a failure is attributed to the candidate(s) that caused it, so the runner can
  revise only those candidates while keeping the passing ones unchanged;
* a judge error can only fail.  Nothing here turns an error into a pass.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from contentos.contracts import HookResult, NeedsReview
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.profiles import PlatformProfile
from contentos.validators import (
    CheckResult,
    find_prohibited_terms,
    validate_hook,
    word_count,
)

#: Every deterministic check produced by ``validate_hook``.
HOOK_CHECK_NAMES: tuple[str, ...] = (
    "hook.schema",
    "hook.count",
    "hook.distinct",
    "hook.length",
    "hook.selected",
    "hook.prohibited",
)

#: Checks that can be attributed to one candidate's text.
CANDIDATE_CHECKS: frozenset[str] = frozenset({"hook.length", "hook.prohibited"})

#: Checks that concern the whole set, not one candidate.
SET_LEVEL_CHECKS: frozenset[str] = frozenset(
    {"hook.schema", "hook.count", "hook.selected"}
)

MAX_CANDIDATES = 3


def _one_check(
    name: str, profile: PlatformProfile
) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        results = validate_hook(output, profile)
        for result in results:
            if result.name == name:
                return result
        return CheckResult(name, False, "the expected hook check did not run")

    check.__name__ = name
    return check


def hook_checks(
    profile: PlatformProfile,
) -> list[Callable[[Any, GateContext], CheckResult]]:
    """Expose each ``validate_hook`` result as its own gate check."""
    return [_one_check(name, profile) for name in HOOK_CHECK_NAMES]


def hook_rubric(
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> Rubric:
    return Rubric(
        agent="hook-writer",
        criteria=criteria_for("hook-writer"),
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )


def evaluate_hook(
    output: Any,
    *,
    profile: PlatformProfile,
    judge: Callable[..., Mapping[str, Any]] | None,
    inputs: Mapping[str, Any] | None = None,
    reference: Mapping[str, Any] | None = None,
    fixtures: Mapping[str, Any] | None = None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> GateResult:
    """Run the deterministic hook checks, then the separate judge."""
    context = GateContext(
        inputs=dict(inputs or {}),
        reference_outputs=dict(reference or {}),
        fixtures=dict(fixtures or {}),
    )
    return run_gate(
        output,
        hook_checks(profile),
        hook_rubric(
            judge=judge, brief=brief, evidence=evidence, min_score=min_score
        ),
        context=context,
    )


def _as_mapping(value: Any) -> dict[str, Any] | None:
    if isinstance(value, Mapping):
        return copy.deepcopy(dict(value))
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return copy.deepcopy(dict(dump()))
    return None


def selected_index(output: Any) -> int | None:
    """Return the zero-based index of the selected candidate, or ``None``."""
    try:
        parsed = HookResult.model_validate(output)
    except Exception:
        return None
    selected = parsed.selected_hook.strip()
    for index, candidate in enumerate(parsed.candidates):
        if candidate.text.strip() == selected:
            return index
    return None


def candidate_failures(
    output: Any, profile: PlatformProfile
) -> dict[int, list[str]] | None:
    """Map a failed candidate index to the reasons its text failed.

    ``None`` means the output is not a usable HookResult, so the failure is
    set-level rather than attributable to one candidate.
    """
    try:
        parsed = HookResult.model_validate(output)
    except Exception:
        return None

    low, high = profile.hook_word_range
    failures: dict[int, list[str]] = {}
    for index, candidate in enumerate(parsed.candidates):
        text = candidate.text.strip()
        problems: list[str] = []
        count = word_count(text)
        if not low <= count <= high:
            problems.append(f"{count} words outside {low}-{high}")
        hits = find_prohibited_terms(text, profile.prohibited_terms)
        if hits:
            problems.append(f"prohibited terms: {hits}")
        if problems:
            failures[index] = problems

    seen: dict[str, int] = {}
    for index, candidate in enumerate(parsed.candidates):
        key = candidate.text.strip().casefold()
        if key in seen:
            failures.setdefault(seen[key], []).append("duplicate candidate")
            failures.setdefault(index, []).append("duplicate candidate")
        else:
            seen[key] = index
    return failures


@dataclass(frozen=True)
class HookAttribution:
    """Which candidates caused a gate failure, and whether it was set-level."""

    failed_indices: tuple[int, ...] = ()
    set_level: bool = False
    judge_error: bool = False
    reason: str = ""


def failure_attribution(
    output: Any, gate: GateResult, profile: PlatformProfile
) -> HookAttribution:
    """Turn a failed gate into the smallest set of candidates to revise."""
    if gate.passed:
        return HookAttribution(reason="gate passed")

    if gate.failure_kind == "judge_error":
        reason = "; ".join(gate.feedback) or "the judge failed"
        return HookAttribution(judge_error=True, reason=reason)

    if gate.failure_kind == "judge":
        index = selected_index(output)
        if index is None:
            return HookAttribution(
                set_level=True,
                reason="the selected hook failed the judge and could not be located",
            )
        return HookAttribution(
            failed_indices=(index,),
            reason="the selected hook failed the judge",
        )

    failed_names = {
        result.name for result in gate.code_results if not result.passed
    }
    reason = "; ".join(gate.feedback) or "the deterministic hook checks failed"

    if failed_names & SET_LEVEL_CHECKS:
        return HookAttribution(set_level=True, reason=reason)

    failures = candidate_failures(output, profile)
    if failures is None:
        return HookAttribution(set_level=True, reason=reason)

    indices = set(failures)
    if "hook.distinct" in failed_names:
        # Distinctness is already attributed to the duplicate slots above.
        if not indices:
            return HookAttribution(set_level=True, reason=reason)
    if "hook.length" in failed_names or "hook.prohibited" in failed_names:
        if not indices:
            return HookAttribution(set_level=True, reason=reason)
    return HookAttribution(
        failed_indices=tuple(sorted(indices)),
        reason=reason,
    )


def merge_revision(
    previous: Any,
    revised: Any,
    failed_indices: tuple[int, ...],
) -> dict[str, Any] | None:
    """Keep passing candidates, take only the revised failed slots.

    The model is asked to keep the passing candidates unchanged, but a prompt
    is not a guarantee.  This function makes the promise deterministic: a
    passing candidate is restored from the previous attempt even if the model
    rewrote it.
    """
    old = _as_mapping(previous)
    new = _as_mapping(revised)
    if old is None or new is None:
        return new or old
    old_candidates = old.get("candidates")
    new_candidates = new.get("candidates")
    if not isinstance(old_candidates, list) or not isinstance(new_candidates, list):
        return new
    if len(old_candidates) != MAX_CANDIDATES or len(new_candidates) != MAX_CANDIDATES:
        return new

    merged = copy.deepcopy(old)
    for index in failed_indices:
        if 0 <= index < MAX_CANDIDATES:
            merged["candidates"][index] = copy.deepcopy(new_candidates[index])

    texts = [str(item.get("text") or "").strip() for item in merged["candidates"]]
    old_selected = str(old.get("selected_hook") or "").strip()
    old_failed_texts = {
        str(old_candidates[index].get("text") or "").strip()
        for index in failed_indices
        if 0 <= index < MAX_CANDIDATES
    }
    new_selected = str(new.get("selected_hook") or "").strip()

    if old_selected and old_selected in texts and old_selected not in old_failed_texts:
        merged["selected_hook"] = old_selected
    elif new_selected and new_selected in texts:
        merged["selected_hook"] = new_selected
    else:
        merged["selected_hook"] = texts[0]
    merged["rationale"] = new.get("rationale") or old.get("rationale") or (
        "The selected hook is the clearest option for this audience."
    )
    merged["status"] = "ok"
    merged["reason"] = None
    return merged


def existing_review(output: Any) -> str | None:
    """Return the reason when the agent itself asked for human review."""
    data = _as_mapping(output)
    if data is None:
        return None
    if data.get("status") != "needs_review":
        return None
    reason = str(data.get("reason") or "").strip()
    return reason or "the hook writer requested human review"


def needs_review_payload(reason: str, *, stage: str = "hook-writer") -> dict[str, Any]:
    return NeedsReview(
        status="needs_review",
        reason=reason,
        stage=stage,
        safe_actions=[
            "stopped instead of returning a hook that failed the gate",
            "kept the passing candidates",
            "reported the failed constraints by name",
        ],
    ).model_dump()


def hook_summary(gate: GateResult) -> dict[str, Any]:
    """A compact, JSON-safe record for the eval report and the hand-off."""
    return {
        "passed": gate.passed,
        "failure_kind": gate.failure_kind,
        "checks": [result.as_dict() for result in gate.code_results],
        "feedback": list(gate.feedback),
        "scores": dict(gate.judge.scores) if gate.judge else {},
    }


__all__ = [
    "CANDIDATE_CHECKS",
    "HOOK_CHECK_NAMES",
    "HookAttribution",
    "MAX_CANDIDATES",
    "SET_LEVEL_CHECKS",
    "candidate_failures",
    "evaluate_hook",
    "existing_review",
    "failure_attribution",
    "hook_checks",
    "hook_rubric",
    "hook_summary",
    "merge_revision",
    "needs_review_payload",
    "selected_index",
]
