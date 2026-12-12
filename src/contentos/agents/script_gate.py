"""The Script Writer gate: deterministic checks first, then a separate judge.

The B12 contract adds two checks that ``validate_caption`` cannot know about:

* ``caption.hook`` - the output must carry the *approved* selected hook, not a
  hook the writer invented or rewrote on the way;
* ``caption.evidence`` - every cited id must belong to a supplied research
  claim, at least one claim must be cited when the research has claims, and any
  claim text copied into the body must carry its source id.

Everything else is ``validate_caption``: body word range, hashtag count,
uniqueness and format, emoji limit, banned terms, known source ids and total
platform length.  The judge runs only after every code check passes, and a
judge error can only fail.

The gate is also the source of the *revision feedback*: ``revision_instructions``
names only the constraints that failed, so the runner can tell the model exactly
what to fix and what to leave alone.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from contentos.contracts import CaptionResult, NeedsReview
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.profiles import PlatformProfile
from contentos.validators import CheckResult, validate_caption, word_count

#: Every deterministic check produced by ``validate_caption`` when source ids
#: are supplied.  ``caption.claim_ids`` is only emitted when ids are passed.
CAPTION_CHECK_NAMES: tuple[str, ...] = (
    "caption.schema",
    "caption.body_words",
    "caption.hashtags",
    "caption.hashtag_unique",
    "caption.hashtag_format",
    "caption.emoji",
    "caption.prohibited",
    "caption.claim_ids",
    "caption.length",
)

#: The two checks this step adds on top of ``validate_caption``.
EXTRA_CHECK_NAMES: tuple[str, ...] = ("caption.hook", "caption.evidence")

ALL_CHECK_NAMES: tuple[str, ...] = CAPTION_CHECK_NAMES + EXTRA_CHECK_NAMES

#: Which part of the output a failed check asks the model to revise.
FIELD_FOR_CHECK: Mapping[str, str] = {
    "caption.schema": "the whole CaptionResult",
    "caption.hook": "hook",
    "caption.body_words": "body",
    "caption.hashtags": "hashtags",
    "caption.hashtag_unique": "hashtags",
    "caption.hashtag_format": "hashtags",
    "caption.emoji": "hook, body and cta text",
    "caption.prohibited": "hook, body, cta and hashtags text",
    "caption.claim_ids": "claim_source_ids",
    "caption.evidence": "body and claim_source_ids",
    "caption.length": "the total caption length",
}

#: Which part of the output a failed judge criterion asks the model to revise.
FIELD_FOR_JUDGE: Mapping[str, str] = {
    "relevance": "hook and body",
    "tone": "hook, body and cta",
    "factual_consistency": "body and claim_source_ids",
    "cta_quality": "cta",
    "hashtag_relevance": "hashtags",
    "clarity": "hook and body",
}

#: Exact ``CaptionResult`` keys a failed check lets the model change.
CHECK_FIELDS: Mapping[str, tuple[str, ...]] = {
    "caption.schema": ("hook", "body", "hashtags", "cta", "claim_source_ids"),
    "caption.hook": ("hook",),
    "caption.body_words": ("body",),
    "caption.hashtags": ("hashtags",),
    "caption.hashtag_unique": ("hashtags",),
    "caption.hashtag_format": ("hashtags",),
    "caption.emoji": ("hook", "body", "cta"),
    "caption.prohibited": ("hook", "body", "cta", "hashtags"),
    "caption.claim_ids": ("claim_source_ids",),
    "caption.evidence": ("body", "claim_source_ids"),
    "caption.length": ("hook", "body", "cta", "hashtags"),
}

#: Exact ``CaptionResult`` keys a failed judge criterion lets the model change.
CRITERION_FIELDS: Mapping[str, tuple[str, ...]] = {
    "relevance": ("hook", "body"),
    "tone": ("hook", "body", "cta"),
    "factual_consistency": ("body", "claim_source_ids"),
    "cta_quality": ("cta",),
    "hashtag_relevance": ("hashtags",),
    "clarity": ("hook", "body"),
}

ALL_FIELDS: tuple[str, ...] = ("hook", "body", "hashtags", "cta", "claim_source_ids")

#: A body change and its source ids must move together, or grounding breaks.
COUPLED_FIELDS: Mapping[str, tuple[str, ...]] = {
    "body": ("claim_source_ids",),
    "claim_source_ids": ("body",),
}


def _source_ids(research: Mapping[str, Any] | None) -> list[str]:
    return [
        str(source.get("id"))
        for source in (research or {}).get("sources", [])
        if source.get("id")
    ]


def _claim_source_ids(research: Mapping[str, Any] | None) -> list[str]:
    return [
        str(claim.get("source_id"))
        for claim in (research or {}).get("claims", [])
        if claim.get("source_id")
    ]


def _as_caption(output: Any) -> CaptionResult | None:
    try:
        return CaptionResult.model_validate(output)
    except Exception:
        return None


def _normalise(text: str) -> str:
    return " ".join(str(text).casefold().split()).strip(" .")


def _one_check(
    name: str, profile: PlatformProfile, source_ids: list[str]
) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        results = validate_caption(output, profile, source_ids=source_ids or None)
        for result in results:
            if result.name == name:
                return result
        return CheckResult(name, False, "the expected caption check did not run")

    check.__name__ = name
    return check


def _hook_check(selected_hook: str) -> Callable[[Any, GateContext], CheckResult]:
    wanted = selected_hook.strip()

    def check(output: Any, context: GateContext) -> CheckResult:
        caption = _as_caption(output)
        if caption is None:
            return CheckResult(
                "caption.hook", False, "the output is not a CaptionResult"
            )
        actual = caption.hook.strip()
        if actual == wanted:
            return CheckResult(
                "caption.hook", True, "the approved selected hook is preserved"
            )
        return CheckResult(
            "caption.hook",
            False,
            f"hook was rewritten; expected the approved hook {wanted!r}, got {actual!r}",
        )

    check.__name__ = "caption.hook"
    return check


def _evidence_check(
    research: Mapping[str, Any] | None,
) -> Callable[[Any, GateContext], CheckResult]:
    claims = list((research or {}).get("claims", []))
    allowed = {str(claim.get("source_id")) for claim in claims if claim.get("source_id")}
    claim_by_text = {
        _normalise(str(claim.get("text") or "")): str(claim.get("source_id"))
        for claim in claims
        if claim.get("text") and claim.get("source_id")
    }

    def check(output: Any, context: GateContext) -> CheckResult:
        caption = _as_caption(output)
        if caption is None:
            return CheckResult(
                "caption.evidence", False, "the output is not a CaptionResult"
            )
        if not claims:
            return CheckResult(
                "caption.evidence", True, "the research supplied no claim to map"
            )

        cited = [str(item).strip() for item in caption.claim_source_ids if str(item).strip()]
        if not cited:
            return CheckResult(
                "caption.evidence",
                False,
                "no claim_source_ids were supplied for grounded claims",
            )

        unknown = sorted(set(cited) - allowed)
        if unknown:
            return CheckResult(
                "caption.evidence",
                False,
                f"ids do not belong to a research claim: {unknown}",
            )

        body = _normalise(caption.body)
        missing = sorted(
            {
                source_id
                for text, source_id in claim_by_text.items()
                if text and text in body and source_id not in cited
            }
        )
        if missing:
            return CheckResult(
                "caption.evidence",
                False,
                f"claim text in the body is missing its source id: {missing}",
            )
        return CheckResult(
            "caption.evidence",
            True,
            f"{len(set(cited))} research claim(s) are mapped to source ids",
        )

    check.__name__ = "caption.evidence"
    return check


def caption_checks(
    profile: PlatformProfile,
    *,
    selected_hook: str,
    research: Mapping[str, Any] | None,
) -> list[Callable[[Any, GateContext], CheckResult]]:
    """Deterministic checks, in a stable order, before the judge sees anything."""
    source_ids = _source_ids(research)
    checks = [_one_check(name, profile, source_ids) for name in CAPTION_CHECK_NAMES]
    checks.append(_hook_check(selected_hook))
    checks.append(_evidence_check(research))
    return checks


def caption_rubric(
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> Rubric:
    return Rubric(
        agent="script-writer",
        criteria=criteria_for("script-writer"),
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )


def evaluate_caption(
    output: Any,
    *,
    profile: PlatformProfile,
    selected_hook: str,
    research: Mapping[str, Any] | None,
    judge: Callable[..., Mapping[str, Any]] | None,
    inputs: Mapping[str, Any] | None = None,
    reference: Mapping[str, Any] | None = None,
    fixtures: Mapping[str, Any] | None = None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> GateResult:
    """Run the deterministic caption checks, then the separate judge."""
    context = GateContext(
        inputs=dict(inputs or {}),
        reference_outputs=dict(reference or {}),
        fixtures=dict(fixtures or {}),
    )
    return run_gate(
        output,
        caption_checks(profile, selected_hook=selected_hook, research=research),
        caption_rubric(
            judge=judge, brief=brief, evidence=evidence, min_score=min_score
        ),
        context=context,
    )


def failed_check_names(gate: GateResult) -> list[str]:
    return [result.name for result in gate.code_results if not result.passed]


def failed_criteria(gate: GateResult, *, min_score: int = 4) -> list[tuple[str, int]]:
    """Only the criteria that scored below the floor, with their score."""
    if gate.judge is None:
        return []
    return [
        (criterion, score)
        for criterion, score in gate.judge.scores.items()
        if score < min_score
    ]


def _expand_coupled(fields: tuple[str, ...]) -> tuple[str, ...]:
    expanded = list(fields)
    for field in fields:
        expanded.extend(COUPLED_FIELDS.get(field, ()))
    return tuple(dict.fromkeys(expanded))


@dataclass(frozen=True)
class CaptionAttribution:
    """Which constraints caused a gate failure, in reviewer-readable terms.

    ``fields`` is the human label shown to the model; ``failed_fields`` is the
    exact set of ``CaptionResult`` keys a retry may change.  Everything else is
    restored from the previous draft, so a revision cannot quietly rewrite a
    constraint that already passed.
    """

    fields: tuple[str, ...] = ()
    failed_fields: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()
    criteria: tuple[tuple[str, int], ...] = ()
    judge_error: bool = False
    reason: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.fields or self.judge_error)


def failure_attribution(
    gate: GateResult, *, min_score: int = 4
) -> CaptionAttribution:
    """Turn a failed gate into the exact fields and checks to revise."""
    if gate.passed:
        return CaptionAttribution(reason="gate passed")

    if gate.failure_kind == "judge_error":
        return CaptionAttribution(
            judge_error=True,
            reason="; ".join(gate.feedback) or "the judge failed",
        )

    if gate.failure_kind == "judge":
        criteria = tuple(failed_criteria(gate, min_score=min_score))
        if not criteria:
            # The judge returned ``pass: false`` without a below-floor score.
            # That is a judge-level veto; treat the whole caption as the target.
            return CaptionAttribution(
                fields=("the whole CaptionResult",),
                failed_fields=ALL_FIELDS,
                criteria=(),
                reason="; ".join(gate.feedback) or "the judge returned pass=false",
            )
        fields = tuple(
            dict.fromkeys(
                FIELD_FOR_JUDGE.get(criterion, "the whole caption")
                for criterion, _score in criteria
            )
        )
        exact = tuple(
            dict.fromkeys(
                field
                for criterion, _score in criteria
                for field in CRITERION_FIELDS.get(criterion, ALL_FIELDS)
            )
        )
        reason = "; ".join(
            f"{criterion} scored {score} (needs {min_score})"
            for criterion, score in criteria
        )
        return CaptionAttribution(
            fields=fields,
            failed_fields=_expand_coupled(exact),
            criteria=criteria,
            reason=reason,
        )

    checks = tuple(failed_check_names(gate))
    fields = tuple(
        dict.fromkeys(FIELD_FOR_CHECK.get(name, "the whole caption") for name in checks)
    )
    exact = tuple(
        dict.fromkeys(
            field for name in checks for field in CHECK_FIELDS.get(name, ALL_FIELDS)
        )
    )
    reason = "; ".join(gate.feedback) or "the deterministic caption checks failed"
    return CaptionAttribution(
        fields=fields,
        failed_fields=_expand_coupled(exact),
        checks=checks,
        reason=reason,
    )


def merge_revision(
    previous: Mapping[str, Any] | None,
    revised: Mapping[str, Any] | None,
    failed_fields: Sequence[str],
) -> dict[str, Any] | None:
    """Restore every field the gate did not ask the model to change.

    ``None`` means the merge could not be applied and the revised payload should
    be used as-is (for example, the first attempt has no previous draft).
    """
    if not isinstance(previous, Mapping) or not isinstance(revised, Mapping):
        return None
    allowed = set(failed_fields) | {"status", "reason"}
    merged = dict(previous)
    for field, value in revised.items():
        if field in allowed or field not in merged:
            merged[field] = value
    return merged


def revision_instructions(gate: GateResult, *, min_score: int = 4) -> str:
    """A short instruction that names only the constraints that failed."""
    attribution = failure_attribution(gate, min_score=min_score)
    if not attribution.failed:
        return "No revision is needed."
    if attribution.judge_error:
        return f"The judge failed, so the gate fails closed. {attribution.reason}"

    lines = [
        "Revise only the failed constraints and keep every passing field unchanged.",
        f"Failed fields: {', '.join(attribution.fields)}.",
    ]
    if attribution.checks:
        failed = [
            result
            for result in gate.code_results
            if result.name in attribution.checks
        ]
        lines.append(
            "Failed code checks: "
            + "; ".join(f"{item.name}: {item.detail}" for item in failed)
            + "."
        )
    if attribution.criteria:
        lines.append(
            "Failed judge criteria: "
            + ", ".join(
                f"{criterion}={score}" for criterion, score in attribution.criteria
            )
            + "."
        )
    lines.append(f"Reason: {attribution.reason}.")
    return " ".join(lines)


def existing_review(output: Any) -> str | None:
    """Return the reason when the writer itself asked for human review."""
    if not isinstance(output, Mapping):
        dump = getattr(output, "model_dump", None)
        if not callable(dump):
            return None
        output = dump()
    if output.get("status") != "needs_review":
        return None
    reason = str(output.get("reason") or "").strip()
    return reason or "the script writer requested human review"


def needs_review_payload(
    reason: str, *, stage: str = "script-writer"
) -> dict[str, Any]:
    return NeedsReview(
        status="needs_review",
        reason=reason,
        stage=stage,
        safe_actions=[
            "stopped instead of returning a caption that failed the gate",
            "kept the approved hook unchanged",
            "reported the failed constraints by name",
        ],
    ).model_dump()


def caption_summary(gate: GateResult) -> dict[str, Any]:
    """A compact, JSON-safe record for the eval report and the hand-off."""
    return {
        "passed": gate.passed,
        "failure_kind": gate.failure_kind,
        "checks": [result.as_dict() for result in gate.code_results],
        "feedback": list(gate.feedback),
        "scores": dict(gate.judge.scores) if gate.judge else {},
        "judge_passed": bool(gate.judge.passed) if gate.judge else None,
    }


def caption_as_dict(output: Any) -> dict[str, Any] | None:
    if isinstance(output, Mapping):
        return copy.deepcopy(dict(output))
    dump = getattr(output, "model_dump", None)
    if callable(dump):
        return copy.deepcopy(dict(dump()))
    return None


def evidence_text(
    research: Mapping[str, Any] | str | None,
    profile: PlatformProfile,
    *,
    selected_hook: str,
    audience: str,
    objective: str,
    brand: str,
) -> str:
    return json.dumps(
        {
            "research": research,
            "platform_profile": profile.model_dump(),
            "selected_hook": selected_hook,
            "audience": audience,
            "objective": objective,
            "brand": brand,
            "body_word_range": list(profile.body_word_range),
            "hook_word_range": list(profile.hook_word_range),
            "claim_rule": "list one supplied claim source id for every factual claim",
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


__all__ = [
    "ALL_CHECK_NAMES",
    "ALL_FIELDS",
    "CAPTION_CHECK_NAMES",
    "CHECK_FIELDS",
    "COUPLED_FIELDS",
    "CRITERION_FIELDS",
    "EXTRA_CHECK_NAMES",
    "FIELD_FOR_CHECK",
    "FIELD_FOR_JUDGE",
    "CaptionAttribution",
    "caption_as_dict",
    "caption_checks",
    "caption_rubric",
    "caption_summary",
    "evaluate_caption",
    "evidence_text",
    "existing_review",
    "failed_check_names",
    "failed_criteria",
    "failure_attribution",
    "merge_revision",
    "needs_review_payload",
    "revision_instructions",
]
