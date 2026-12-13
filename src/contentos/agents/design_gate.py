"""The Designer gate: real-file code checks first, then a separate judge.

``validate_design`` already proves the schema, the declared dimensions and the
actual image (exists, decodes, format, exact size, byte limit, SHA-256).  B13 adds
three checks that the contract alone cannot make:

* ``design.alt_text`` - useful alt text, not a label such as ``image``;
* ``design.layout`` - the declared layout is one of the three renderer layouts
  and the file name proves which layout produced the asset;
* ``design.asset_path`` - the asset is inside the project, so a model cannot
  point at an arbitrary file on disk.

The judge sees only a candidate that passed every code check, and a judge error
fails closed.  Retry feedback names only the constraints that failed so the next
attempt can keep everything that already passed.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from contentos.contracts import DesignResult, NeedsReview
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.profiles import PlatformProfile
from contentos.settings import PROJECT_ROOT
from contentos.validators import CheckResult, validate_design

#: Checks emitted by ``validate_design`` in order.
DESIGN_CHECK_NAMES: tuple[str, ...] = (
    "design.schema",
    "design.dimensions",
    "image.exists",
    "image.decode",
    "image.format",
    "image.size",
    "image.bytes",
    "image.hash",
)

#: B13 additions.
EXTRA_CHECK_NAMES: tuple[str, ...] = (
    "design.asset_path",
    "design.alt_text",
    "design.layout",
)

ALL_CHECK_NAMES: tuple[str, ...] = DESIGN_CHECK_NAMES + EXTRA_CHECK_NAMES

LAYOUTS: tuple[str, ...] = ("headline", "checklist", "split")

#: Which part of the output a failed check asks the designer to revise.
FIELD_FOR_CHECK: Mapping[str, str] = {
    "design.schema": "the whole DesignResult",
    "design.dimensions": "width and height, then re-render",
    "design.asset_path": "asset_path",
    "design.alt_text": "alt_text",
    "design.layout": "layout, then re-render",
    "image.exists": "asset_path, then re-render",
    "image.decode": "asset_path, then re-render",
    "image.format": "asset_path, then re-render",
    "image.size": "asset_path, then re-render",
    "image.bytes": "asset_path, then re-render",
    "image.hash": "asset_hash and asset_path, then re-render",
}

#: Exact ``DesignResult`` keys a failed check lets the model change.
CHECK_FIELDS: Mapping[str, tuple[str, ...]] = {
    "design.schema": (
        "concept",
        "layout",
        "asset_path",
        "width",
        "height",
        "alt_text",
        "asset_hash",
    ),
    "design.dimensions": ("width", "height", "asset_path", "asset_hash"),
    "design.asset_path": ("asset_path", "asset_hash"),
    "design.alt_text": ("alt_text",),
    "design.layout": ("layout", "asset_path", "asset_hash"),
    "image.exists": ("asset_path", "asset_hash"),
    "image.decode": ("asset_path", "asset_hash"),
    "image.format": ("asset_path", "asset_hash"),
    "image.size": ("asset_path", "asset_hash", "width", "height"),
    "image.bytes": ("asset_path", "asset_hash"),
    "image.hash": ("asset_path", "asset_hash"),
}

#: Which part of the output a failed judge criterion asks the designer to revise.
FIELD_FOR_JUDGE: Mapping[str, str] = {
    "readability": "layout and alt_text, then re-render",
    "relevance_to_caption": "concept and layout, then re-render",
    "brand_fit": "concept, layout and alt_text, then re-render",
    "composition": "layout and concept, then re-render",
}

#: A judge failure on a visual artifact can always require a new render.
CRITERION_FIELDS: Mapping[str, tuple[str, ...]] = {
    "readability": (
        "concept",
        "layout",
        "alt_text",
        "asset_path",
        "asset_hash",
        "width",
        "height",
    ),
    "relevance_to_caption": (
        "concept",
        "layout",
        "asset_path",
        "asset_hash",
        "width",
        "height",
    ),
    "brand_fit": (
        "concept",
        "layout",
        "alt_text",
        "asset_path",
        "asset_hash",
        "width",
        "height",
    ),
    "composition": (
        "concept",
        "layout",
        "asset_path",
        "asset_hash",
        "width",
        "height",
    ),
}

ALL_FIELDS: tuple[str, ...] = (
    "concept",
    "layout",
    "asset_path",
    "width",
    "height",
    "alt_text",
    "asset_hash",
)

#: A new layout or asset also changes the declared hash and path.
COUPLED_FIELDS: Mapping[str, tuple[str, ...]] = {
    "layout": ("asset_path", "asset_hash"),
    "asset_path": ("asset_hash",),
    "asset_hash": ("asset_path",),
}


def _as_design(output: Any) -> DesignResult | None:
    try:
        return DesignResult.model_validate(output)
    except Exception:
        return None


def _one_check(
    name: str, profile: PlatformProfile, asset_root: Path | None
) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        results = validate_design(output, profile, asset_root=asset_root)
        for result in results:
            if result.name == name:
                return result
        return CheckResult(name, False, "the expected design check did not run")

    check.__name__ = name
    return check


def _resolved_asset(output: Any, asset_root: Path | None) -> Path | None:
    design = _as_design(output)
    if design is None:
        return None
    path = Path(design.asset_path)
    if asset_root is not None and not path.is_absolute():
        path = Path(asset_root) / path
    return path


def _asset_path_check(
    asset_root: Path | None,
) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        design = _as_design(output)
        if design is None:
            return CheckResult(
                "design.asset_path", False, "the output is not a DesignResult"
            )
        path = _resolved_asset(output, asset_root)
        assert path is not None
        root = PROJECT_ROOT.resolve()
        try:
            path.resolve().relative_to(root)
        except (OSError, ValueError):
            return CheckResult(
                "design.asset_path",
                False,
                f"asset_path is outside the project: {design.asset_path!r}",
            )
        return CheckResult(
            "design.asset_path", True, "asset_path is inside the project"
        )

    check.__name__ = "design.asset_path"
    return check


def _alt_text_check() -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        design = _as_design(output)
        if design is None:
            return CheckResult(
                "design.alt_text", False, "the output is not a DesignResult"
            )
        words = design.alt_text.split()
        if not 8 <= len(design.alt_text) <= 300:
            return CheckResult(
                "design.alt_text",
                False,
                f"alt_text is {len(design.alt_text)} characters; expected 8-300",
            )
        if len(words) < 3:
            return CheckResult(
                "design.alt_text",
                False,
                f"alt_text has {len(words)} words; expected at least 3",
            )
        return CheckResult(
            "design.alt_text", True, f"alt_text is {len(words)} descriptive words"
        )

    check.__name__ = "design.alt_text"
    return check


def _layout_check() -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        design = _as_design(output)
        if design is None:
            return CheckResult(
                "design.layout", False, "the output is not a DesignResult"
            )
        layout = design.layout.strip().casefold()
        if layout not in LAYOUTS:
            return CheckResult(
                "design.layout",
                False,
                f"layout {design.layout!r} is not one of {LAYOUTS}",
            )
        name = Path(design.asset_path).name
        if f"-{layout}-" not in name:
            return CheckResult(
                "design.layout",
                False,
                "the declared layout is not the layout that produced the file",
            )
        return CheckResult(
            "design.layout", True, f"layout {layout!r} matches the file name"
        )

    check.__name__ = "design.layout"
    return check


def design_checks(
    profile: PlatformProfile, *, asset_root: Path | None = None
) -> list[Callable[[Any, GateContext], CheckResult]]:
    """Deterministic checks, in a stable order, before the judge sees anything."""
    checks = [
        _one_check(name, profile, asset_root) for name in DESIGN_CHECK_NAMES
    ]
    checks.append(_asset_path_check(asset_root))
    checks.append(_alt_text_check())
    checks.append(_layout_check())
    return checks


def design_rubric(
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> Rubric:
    return Rubric(
        agent="designer",
        criteria=criteria_for("designer"),
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )


def evaluate_design(
    output: Any,
    *,
    profile: PlatformProfile,
    judge: Callable[..., Mapping[str, Any]] | None,
    asset_root: Path | None = None,
    inputs: Mapping[str, Any] | None = None,
    reference: Mapping[str, Any] | None = None,
    fixtures: Mapping[str, Any] | None = None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> GateResult:
    """Run the deterministic design checks, then the separate judge."""
    context = GateContext(
        inputs=dict(inputs or {}),
        reference_outputs=dict(reference or {}),
        fixtures=dict(fixtures or {}),
    )
    return run_gate(
        output,
        design_checks(profile, asset_root=asset_root),
        design_rubric(
            judge=judge, brief=brief, evidence=evidence, min_score=min_score
        ),
        context=context,
    )


def failed_check_names(gate: GateResult) -> list[str]:
    return [result.name for result in gate.code_results if not result.passed]


def failed_criteria(gate: GateResult, *, min_score: int = 4) -> list[tuple[str, int]]:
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
class DesignAttribution:
    """Which constraints caused a gate failure, in reviewer-readable terms."""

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
) -> DesignAttribution:
    """Turn a failed gate into the exact fields and checks to revise."""
    if gate.passed:
        return DesignAttribution(reason="gate passed")

    if gate.failure_kind == "judge_error":
        return DesignAttribution(
            judge_error=True,
            reason="; ".join(gate.feedback) or "the judge failed",
        )

    if gate.failure_kind == "judge":
        criteria = tuple(failed_criteria(gate, min_score=min_score))
        if not criteria:
            return DesignAttribution(
                fields=("the whole DesignResult",),
                failed_fields=ALL_FIELDS,
                criteria=(),
                reason="; ".join(gate.feedback) or "the judge returned pass=false",
            )
        fields = tuple(
            dict.fromkeys(
                FIELD_FOR_JUDGE.get(criterion, "the whole design")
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
        return DesignAttribution(
            fields=fields,
            failed_fields=_expand_coupled(exact),
            criteria=criteria,
            reason=reason,
        )

    checks = tuple(failed_check_names(gate))
    fields = tuple(
        dict.fromkeys(FIELD_FOR_CHECK.get(name, "the whole design") for name in checks)
    )
    exact = tuple(
        dict.fromkeys(
            field for name in checks for field in CHECK_FIELDS.get(name, ALL_FIELDS)
        )
    )
    reason = "; ".join(gate.feedback) or "the deterministic design checks failed"
    return DesignAttribution(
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
    """Restore every field the gate did not ask the model to change."""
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
    """Return the reason when the designer itself asked for human review."""
    if not isinstance(output, Mapping):
        dump = getattr(output, "model_dump", None)
        if not callable(dump):
            return None
        output = dump()
    if output.get("status") != "needs_review":
        return None
    reason = str(output.get("reason") or "").strip()
    return reason or "the designer requested human review"


def needs_review_payload(
    reason: str, *, stage: str = "designer"
) -> dict[str, Any]:
    return NeedsReview(
        status="needs_review",
        reason=reason,
        stage=stage,
        safe_actions=[
            "stopped instead of returning an unverified image",
            "reported the failed visual constraints by name",
            "did not describe a file that was not produced",
        ],
    ).model_dump()


def design_summary(gate: GateResult) -> dict[str, Any]:
    """A compact, JSON-safe record for the eval report and the hand-off."""
    return {
        "passed": gate.passed,
        "failure_kind": gate.failure_kind,
        "checks": [result.as_dict() for result in gate.code_results],
        "feedback": list(gate.feedback),
        "scores": dict(gate.judge.scores) if gate.judge else {},
        "judge_passed": bool(gate.judge.passed) if gate.judge else None,
    }


def design_as_dict(output: Any) -> dict[str, Any] | None:
    if isinstance(output, Mapping):
        return copy.deepcopy(dict(output))
    dump = getattr(output, "model_dump", None)
    if callable(dump):
        return copy.deepcopy(dict(dump()))
    return None


def evidence_text(
    caption: Mapping[str, Any] | str | None,
    profile: PlatformProfile,
    *,
    visual_brief: str,
    brand_palette: Sequence[str] | None,
    brand: str,
) -> str:
    return json.dumps(
        {
            "caption": caption,
            "platform_profile": profile.model_dump(),
            "visual_brief": visual_brief,
            "brand_palette": list(brand_palette or ()),
            "brand": brand,
            "required_width": profile.image_width,
            "required_height": profile.image_height,
            "required_format": profile.format,
            "max_image_bytes": profile.max_image_bytes,
            "layouts": list(LAYOUTS),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


__all__ = [
    "ALL_CHECK_NAMES",
    "ALL_FIELDS",
    "CHECK_FIELDS",
    "COUPLED_FIELDS",
    "CRITERION_FIELDS",
    "DESIGN_CHECK_NAMES",
    "EXTRA_CHECK_NAMES",
    "FIELD_FOR_CHECK",
    "FIELD_FOR_JUDGE",
    "LAYOUTS",
    "DesignAttribution",
    "design_as_dict",
    "design_checks",
    "design_rubric",
    "design_summary",
    "evaluate_design",
    "evidence_text",
    "existing_review",
    "failed_check_names",
    "failed_criteria",
    "failure_attribution",
    "merge_revision",
    "needs_review_payload",
    "revision_instructions",
]
