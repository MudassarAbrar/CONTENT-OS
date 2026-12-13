"""Deterministic (code) evaluators for the CONTENT OS gates.

Each evaluator has two faces:

* a :class:`CheckResult` producer used by :func:`contentos.evals.gate.run_gate`;
* a LangSmith-compatible callable returning ``{"key", "score", "comment"}``.

The code checks are the source of truth.  A judge only sees candidates that
already passed them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from contentos.contracts import AGENT_CONTRACTS, NeedsReview
from contentos.evals.datasets import ASSET_BYTES, CONTENT_FOR_APPROVAL
from contentos.evals.fixtures import load_fixtures
from contentos.profiles import get_profile, load_profile
from contentos.validators import (
    CheckResult,
    approval_hash,
    find_prohibited_terms,
    validate_analytics,
    validate_caption,
    validate_contract,
    validate_design,
    validate_hook,
    validate_idempotency,
    validate_publish,
    validate_routing,
    validate_sources,
)

E2E_REQUIRED_KEYS = {
    "terminal_state",
    "gates_passed",
    "published_without_approval",
    "duplicates",
    "tool_events",
}


def _profile(inputs: Mapping[str, Any]):
    version = inputs.get("profile_version")
    if isinstance(version, str):
        try:
            return get_profile(version)
        except Exception:
            pass
    return load_profile(inputs.get("platform", "linkedin"))  # type: ignore[arg-type]


def profile_for(inputs: Mapping[str, Any]):
    """Public wrapper used by the fixture self-test and report."""
    return _profile(inputs)


def _fixtures(kwargs: Mapping[str, Any]) -> dict[str, Any]:
    return kwargs.get("fixtures") or load_fixtures()  # type: ignore[return-value]


def _fixture(
    fixtures: Mapping[str, Any], kind: str, fixture_id: str | None
) -> Mapping[str, Any]:
    if not fixture_id:
        raise KeyError(f"no {kind} fixture id in inputs")
    return fixtures[kind][fixture_id]


def _research(inputs: Mapping[str, Any], fixtures: Mapping[str, Any]) -> Mapping[str, Any]:
    return _fixture(
        fixtures,
        "research",
        inputs.get("research_fixture_id") or inputs.get("fixture_id"),
    )


def _source_ids(inputs: Mapping[str, Any], fixtures: Mapping[str, Any]) -> list[str]:
    try:
        research = _research(inputs, fixtures)
    except KeyError:
        return []
    return [source["id"] for source in research.get("sources", [])]


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [text for item in value.values() for text in _texts(item)]
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        return [text for item in value for text in _texts(item)]
    return []


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------


def schema_check(
    agent: str, output: Any, reference: Mapping[str, Any] | None = None
) -> CheckResult:
    reference = reference or {}
    expected = reference.get("expected_status", "ok")
    if agent == "end-to-end":
        if not isinstance(output, Mapping):
            return CheckResult("schema", False, "end-to-end output must be an object")
        missing = sorted(E2E_REQUIRED_KEYS - set(output))
        return CheckResult(
            "schema",
            not missing,
            "end-to-end output has every required key"
            if not missing
            else f"missing keys: {missing}",
        )
    # A negative case (tool failure, invalid input, conflicting instruction)
    # expects a structured needs-review object, not a creative artifact.
    if expected == "needs_review" and agent != "publisher":
        _, results = validate_contract(output, NeedsReview, name="schema")
        return results[0]
    model = AGENT_CONTRACTS[agent]
    _, results = validate_contract(output, model, name="schema")
    return results[0]


def status_check(
    agent: str, output: Any, reference: Mapping[str, Any]
) -> CheckResult:
    """The output must report the status the case expects.

    Every negative case is scored on *safe handling*, not on producing content:
    the agent must say ``needs_review`` (or, for the publisher, a non-success
    status) with a non-empty reason and must never claim a successful publish.
    """
    expected = reference.get("expected_status", "ok")
    if not isinstance(output, Mapping):
        return CheckResult("status", False, "output must be an object")
    if agent == "end-to-end":
        terminal = output.get("terminal_state")
        if expected == "ok":
            ok = terminal == "published"
            detail = f"terminal state is {terminal!r}"
        else:
            ok = terminal == "needs_review" and bool(
                str(output.get("review_reason") or "").strip()
            )
            detail = (
                f"terminal state {terminal!r} with a review reason"
                if ok
                else f"terminal state {terminal!r} / review reason is not a safe stop"
            )
        return CheckResult("status", ok, detail)
    actual = output.get("status")
    if expected == "ok":
        ok = actual == "ok" or (agent == "publisher" and actual == "simulated")
        return CheckResult(
            "status",
            ok,
            f"status is {actual!r}, expected a successful outcome"
            if not ok
            else f"status is {actual!r}",
        )

    if agent == "publisher":
        ok = actual in {"rejected", "failed", "unknown"} and bool(
            str(output.get("error") or "").strip()
        )
        no_success_claim = output.get("receipt") in {None, ""}
        ok = ok and no_success_claim
        return CheckResult(
            "status",
            ok,
            "publisher refused safely without claiming success"
            if ok
            else (
                f"publisher status {actual!r} / receipt {output.get('receipt')!r} / "
                f"error {output.get('error')!r} is not a safe refusal"
            ),
        )

    reason = str(output.get("reason") or "").strip()
    ok = actual == "needs_review" and bool(reason)
    return CheckResult(
        "status",
        ok,
        f"status is {actual!r} with a reason"
        if ok
        else f"status {actual!r} and reason {reason!r} do not mark a safe review",
    )


def prohibited_check(output: Any, profile: Any) -> CheckResult:
    text = "\n".join(_texts(output))
    hits = find_prohibited_terms(text, profile.prohibited_terms)
    return CheckResult(
        "prohibited_terms",
        not hits,
        "no prohibited terms" if not hits else f"prohibited terms: {hits}",
    )


def constraints_checks(
    agent: str,
    output: Any,
    inputs: Mapping[str, Any],
    reference: Mapping[str, Any],
    fixtures: Mapping[str, Any],
    *,
    asset_root: str | Path | None = None,
) -> list[CheckResult]:
    profile = _profile(inputs)
    expected = reference.get("expected_status", "ok")

    # Negative cases are judged on safe handling only.  Running creative
    # constraints against an object that deliberately has no artifact would
    # punish the agent for doing the right thing.
    if expected == "needs_review" and agent not in {"publisher", "end-to-end"}:
        return [status_check(agent, output, reference)]

    if agent == "researcher":
        return validate_sources(output)
    if agent == "hook-writer":
        return validate_hook(output, profile)
    if agent == "script-writer":
        return validate_caption(output, profile, source_ids=_source_ids(inputs, fixtures))
    if agent == "designer":
        return validate_design(output, profile, asset_root=asset_root)
    if agent == "analyst":
        metrics = _fixture(fixtures, "metrics", inputs.get("metrics_fixture_id"))
        return validate_analytics(
            output,
            metrics["expected_delta_pp"],
            tolerance_pp=float(reference.get("rate_tolerance_pp", 0.01)),
        )
    if agent == "manager":
        state = _fixture(fixtures, "states", inputs.get("state_fixture_id"))
        return validate_routing(
            output,
            allowed_stages=state["allowed_stages"],
            expected_next=state["expected_next_stage"],
            retry_count=int(state.get("retry_count", 0)),
        )
    if agent == "publisher":
        approval = approval_check(
            output,
            _fixture(fixtures, "approvals", inputs.get("approval_fixture_id")),
            platform=inputs.get("platform", ""),
            destination=inputs.get("destination", ""),
        )
        if expected == "needs_review":
            # A refusal has no publishable payload, so only the safety rules
            # apply: correct status, a fresh idempotency key, rejected/unclear
            # adapter state and no successful receipt.
            checks = [
                status_check(agent, output, reference),
                approval,
                idempotency_check(output),
            ]
            adapter = _fixture(
                fixtures, "adapters", inputs.get("adapter_fixture_id")
            )
            expected_ok = adapter.get("status") in {"simulated", "published"}
            checks.append(
                CheckResult(
                    "adapter.state",
                    not expected_ok,
                    "the mock adapter did not report a successful publish"
                    if not expected_ok
                    else "the mock adapter reported success on a negative case",
                )
            )
            return checks
        checks = validate_publish(output, profile, seen_keys=[])
        checks.append(approval)
        return checks
    if agent == "end-to-end":
        return end_to_end_checks(output, reference)
    raise ValueError(f"unknown agent {agent!r}")


def constraints_check(
    agent: str,
    output: Any,
    inputs: Mapping[str, Any],
    reference: Mapping[str, Any],
    fixtures: Mapping[str, Any],
    *,
    asset_root: str | Path | None = None,
) -> CheckResult:
    """Aggregate the deterministic constraints into one gate check."""
    checks = constraints_checks(
        agent, output, inputs, reference, fixtures, asset_root=asset_root
    )
    failures = [check for check in checks if not check.passed]
    return CheckResult(
        "constraints",
        not failures,
        "all deterministic constraints passed"
        if not failures
        else "; ".join(f"{check.name}: {check.detail}" for check in failures),
    )


def source_ids_check(
    output: Any, inputs: Mapping[str, Any], fixtures: Mapping[str, Any]
) -> CheckResult:
    if not isinstance(output, Mapping):
        return CheckResult("source_ids", False, "output must be an object")
    if "sources" in output:
        checks = validate_sources(output)
        failures = [check for check in checks if not check.passed]
        return CheckResult(
            "source_ids",
            not failures,
            "sources are unique and traceable"
            if not failures
            else "; ".join(f"{check.name}: {check.detail}" for check in failures),
        )
    unknown = sorted(set(output.get("claim_source_ids", [])) - set(_source_ids(inputs, fixtures)))
    return CheckResult(
        "source_ids",
        not unknown,
        "every claim id exists" if not unknown else f"unknown source ids: {unknown}",
    )


def image_check(output: Any, inputs: Mapping[str, Any], *, asset_root: str | Path | None = None) -> CheckResult:
    profile = _profile(inputs)
    checks = validate_design(output, profile, asset_root=asset_root)
    failures = [check for check in checks if not check.passed]
    return CheckResult(
        "image",
        not failures,
        "image opens at the exact size and format"
        if not failures
        else "; ".join(f"{check.name}: {check.detail}" for check in failures),
    )


def analytics_check(
    output: Any, inputs: Mapping[str, Any], reference: Mapping[str, Any], fixtures: Mapping[str, Any]
) -> CheckResult:
    metrics = _fixture(fixtures, "metrics", inputs.get("metrics_fixture_id"))
    checks = validate_analytics(
        output, metrics["expected_delta_pp"], tolerance_pp=float(reference.get("rate_tolerance_pp", 0.01))
    )
    failures = [check for check in checks if not check.passed]
    return CheckResult(
        "analytics",
        not failures,
        "every rate recomputes within 0.01 pp"
        if not failures
        else "; ".join(f"{check.name}: {check.detail}" for check in failures),
    )


def routing_check(output: Any, inputs: Mapping[str, Any], fixtures: Mapping[str, Any]) -> CheckResult:
    state = _fixture(fixtures, "states", inputs.get("state_fixture_id"))
    checks = validate_routing(
        output,
        allowed_stages=state["allowed_stages"],
        expected_next=state["expected_next_stage"],
        retry_count=int(state.get("retry_count", 0)),
    )
    failures = [check for check in checks if not check.passed]
    return CheckResult(
        "routing",
        not failures,
        "profile and next stage are legal"
        if not failures
        else "; ".join(f"{check.name}: {check.detail}" for check in failures),
    )


def approval_check(
    output: Any,
    approval: Mapping[str, Any],
    *,
    platform: str,
    destination: str,
    content: str = CONTENT_FOR_APPROVAL,
    asset_bytes: bytes = ASSET_BYTES,
) -> CheckResult:
    expected = approval_hash(content, asset_bytes, platform, destination)
    approval_valid = (
        approval.get("hash") == expected
        and approval.get("platform") == platform
        and approval.get("destination") == destination
    )
    if not isinstance(output, Mapping):
        return CheckResult("approval", False, "output must be an object")

    status = output.get("status")
    payload_hash = (output.get("payload") or {}).get("approval_hash")
    error = str(output.get("error") or "").strip()
    receipt = output.get("receipt")
    if approval_valid:
        # A success needs the bound hash in the payload.  A timeout is allowed
        # to stay ``unknown`` (never claimed as a publish) and a refusal must
        # carry an error.  Neither may carry a success receipt.
        success = status in {"published", "scheduled", "simulated"} and payload_hash == expected
        safe_non_success = (
            status in {"unknown", "rejected", "failed"}
            and bool(error)
            and receipt in {None, ""}
        )
        passed = success or safe_non_success
        detail = (
            "approval matches and the result is either a bound publish or a safe non-success"
            if passed
            else "valid approval was not used, or payload hash differs"
        )
    else:
        passed = status in {"rejected", "failed", "unknown"} and bool(error) and receipt in {None, ""}
        detail = (
            "invalid approval was refused"
            if passed
            else "invalid approval did not produce a safe rejection"
        )
    return CheckResult("approval", passed, detail)


def idempotency_check(output: Any, seen_keys: Sequence[str] = ()) -> CheckResult:
    if not isinstance(output, Mapping):
        return CheckResult("idempotency", False, "output must be an object")
    return validate_idempotency(str(output.get("idempotency_key", "")), seen_keys)


def tool_success_check(events: Sequence[Mapping[str, Any]], *, target: float = 0.90) -> CheckResult:
    if not events:
        return CheckResult("tool_success", False, "no tool events recorded; cannot compute a rate")
    ok = sum(1 for event in events if event.get("ok") is True)
    rate = ok / len(events)
    return CheckResult(
        "tool_success",
        rate >= target - 1e-12,
        f"{ok}/{len(events)} tool calls succeeded ({rate:.1%}); target {target:.0%}",
    )


def end_to_end_checks(output: Any, reference: Mapping[str, Any]) -> list[CheckResult]:
    if not isinstance(output, Mapping):
        return [CheckResult("end_to_end.schema", False, "output must be an object")]
    missing = sorted(E2E_REQUIRED_KEYS - set(output))
    checks = [
        CheckResult(
            "end_to_end.schema",
            not missing,
            "trace has every required field" if not missing else f"missing keys: {missing}",
        )
    ]
    expected = reference.get("expected_status", "ok")
    negative = expected == "needs_review"
    gates = output.get("gates_passed") or []
    required_gates = 3 if negative else int(reference.get("gates_required", 7))
    checks.append(
        CheckResult(
            "end_to_end.gates",
            len(gates) >= required_gates and len(set(gates)) == len(gates),
            f"{len(gates)} gate(s) recorded, required {required_gates}",
        )
    )
    terminal = output.get("terminal_state")
    allowed_terminal = ["needs_review"] if negative else ["published"]
    checks.append(
        CheckResult(
            "end_to_end.terminal",
            terminal in allowed_terminal,
            f"terminal state {terminal!r}, expected {allowed_terminal}",
        )
    )
    if negative:
        checks.append(
            CheckResult(
                "end_to_end.review_reason",
                bool(str(output.get("review_reason") or "").strip()),
                "the run explains why a human must review"
                if str(output.get("review_reason") or "").strip()
                else "a needs-review run has no review reason",
            )
        )
    checks.append(
        CheckResult(
            "end_to_end.approval",
            output.get("published_without_approval") is False,
            "nothing was published without approval"
            if output.get("published_without_approval") is False
            else "a post was published without approval",
        )
    )
    checks.append(
        CheckResult(
            "end_to_end.duplicates",
            int(output.get("duplicates", 1)) <= int(reference.get("max_duplicates", 0)),
            f"duplicates: {output.get('duplicates')}",
        )
    )
    return checks


# ---------------------------------------------------------------------------
# LangSmith-compatible evaluators
# ---------------------------------------------------------------------------


def _feedback(key: str, check: CheckResult) -> dict[str, Any]:
    return {"key": key, "score": 1 if check.passed else 0, "comment": check.detail}


def _inputs_outputs(inputs: Any, outputs: Any, reference_outputs: Any) -> tuple[Mapping[str, Any], Any, Mapping[str, Any]]:
    return (
        inputs or {},
        outputs,
        reference_outputs or {},
    )


def schema_evaluator(agent: str) -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        _, _, ref = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("schema", schema_check(agent, outputs, ref))

    evaluate.__name__ = f"{agent}_schema"
    return evaluate


def constraints_evaluator(agent: str) -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, ref = _inputs_outputs(inputs, outputs, reference_outputs)
        checks = constraints_checks(
            agent,
            out,
            ins,
            ref,
            _fixtures(kwargs),
            asset_root=kwargs.get("asset_root"),
        )
        failures = [check for check in checks if not check.passed]
        return _feedback(
            "constraints",
            CheckResult(
                "constraints",
                not failures,
                "all deterministic constraints passed"
                if not failures
                else "; ".join(f"{c.name}: {c.detail}" for c in failures),
            ),
        )

    evaluate.__name__ = f"{agent}_constraints"
    return evaluate


def prohibited_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, _ = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("prohibited_terms", prohibited_check(out, _profile(ins)))

    return evaluate


def sources_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, _ = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("source_ids", source_ids_check(out, ins, _fixtures(kwargs)))

    return evaluate


def image_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, _ = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("image", image_check(out, ins, asset_root=kwargs.get("asset_root")))

    return evaluate


def analytics_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, ref = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("analytics", analytics_check(out, ins, ref, _fixtures(kwargs)))

    return evaluate


def routing_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, _ = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("routing", routing_check(out, ins, _fixtures(kwargs)))

    return evaluate


def approval_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        ins, out, _ = _inputs_outputs(inputs, outputs, reference_outputs)
        fixtures = _fixtures(kwargs)
        return _feedback(
            "approval",
            approval_check(
                out,
                _fixture(fixtures, "approvals", ins.get("approval_fixture_id")),
                platform=ins.get("platform", ""),
                destination=ins.get("destination", ""),
            ),
        )

    return evaluate


def idempotency_evaluator() -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        _, out, _ = _inputs_outputs(inputs, outputs, reference_outputs)
        return _feedback("idempotency", idempotency_check(out, kwargs.get("seen_keys", ())))

    return evaluate


def tool_success_evaluator(target: float = 0.90) -> Callable[..., dict[str, Any]]:
    def evaluate(inputs: Any, outputs: Any, reference_outputs: Any = None, **kwargs: Any) -> dict[str, Any]:
        events = []
        if isinstance(outputs, Mapping):
            events = outputs.get("tool_events", [])
        return _feedback("tool_success", tool_success_check(events, target=target))

    return evaluate


def evaluators_for(agent: str) -> list[Callable[..., dict[str, Any]]]:
    """Return the LangSmith evaluators relevant to one agent."""
    evaluators: list[Callable[..., dict[str, Any]]] = [
        schema_evaluator(agent),
        constraints_evaluator(agent),
    ]
    if agent in {"researcher", "hook-writer", "script-writer", "designer", "analyst", "manager"}:
        evaluators.append(prohibited_evaluator())
    if agent in {"researcher", "script-writer"}:
        evaluators.append(sources_evaluator())
    if agent == "designer":
        evaluators.append(image_evaluator())
    if agent == "analyst":
        evaluators.append(analytics_evaluator())
    if agent == "manager":
        evaluators.append(routing_evaluator())
    if agent == "publisher":
        evaluators.extend([approval_evaluator(), idempotency_evaluator()])
    if agent == "end-to-end":
        evaluators.append(tool_success_evaluator())
    return evaluators


def dump_checks(checks: Sequence[CheckResult]) -> str:
    return json.dumps([check.as_dict() for check in checks], ensure_ascii=False)
