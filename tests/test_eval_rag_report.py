"""RAG evaluators and the metrics report."""

from __future__ import annotations

import pytest

from contentos.evals.rag import (
    RagCase,
    evaluate_rag,
    load_rag_cases,
    rag_evaluator,
    scripted_rag_judge,
)
from contentos.evals.report import (
    AGENT_TARGETS,
    RunRecord,
    build_report,
    format_report,
)


def judges(score: int = 5, reason: str = "supported"):
    return {
        criterion: scripted_rag_judge(score, reason)
        for criterion in (
            "correctness",
            "relevance",
            "groundedness",
            "retrieval_relevance",
        )
    }


def case() -> RagCase:
    return RagCase(
        question="Why document the workflow?",
        answer="So the team repeats less work.",
        context="Teams that write it down repeat less work.",
        reference="It reduces repeated work.",
        case_id="rag-test",
    )


def test_all_four_criteria_are_scored_separately() -> None:
    result = evaluate_rag(case(), judges())
    assert result["passed"] is True
    assert set(result["criteria"]) == {
        "correctness",
        "relevance",
        "groundedness",
        "retrieval_relevance",
    }
    assert all(item["score"] == 5 for item in result["criteria"].values())


def test_a_low_score_fails_that_criterion_only() -> None:
    custom = judges()
    custom["retrieval_relevance"] = scripted_rag_judge(3, "retrieved passage is weak")
    result = evaluate_rag(case(), custom)
    assert result["passed"] is False
    assert result["criteria"]["retrieval_relevance"]["passed"] is False
    assert result["criteria"]["correctness"]["passed"] is True


@pytest.mark.parametrize(
    "reply",
    [
        {"score": 0, "reason": "bad"},
        {"score": 6, "reason": "bad"},
        {"score": 5, "reason": "  "},
        {"score": 5},
        {"reason": "no score"},
        "not a mapping",
        None,
    ],
)
def test_malformed_rag_reply_fails_closed(reply) -> None:
    custom = judges()
    custom["correctness"] = lambda **kwargs: reply
    result = evaluate_rag(case(), custom)
    assert result["passed"] is False
    assert result["criteria"]["correctness"]["score"] is None


def test_raising_rag_judge_fails_closed() -> None:
    def broken(**kwargs):
        raise RuntimeError("judge unavailable")

    custom = judges()
    custom["groundedness"] = broken
    result = evaluate_rag(case(), custom)
    assert result["passed"] is False
    assert "judge error" in result["criteria"]["groundedness"]["reason"]


def test_missing_rag_judge_is_a_programming_error() -> None:
    with pytest.raises(ValueError):
        evaluate_rag(case(), {"correctness": scripted_rag_judge()})


def test_frozen_rag_cases_load() -> None:
    try:
        cases = load_rag_cases()
    except FileNotFoundError:
        pytest.skip("fixtures have not been written yet")
    assert len(cases) == 4
    assert {item.case_id for item in cases} == {f"rag-0{n}" for n in range(1, 5)}


def test_langsmith_rag_evaluator_shape() -> None:
    evaluator = rag_evaluator("groundedness", scripted_rag_judge(4, "quoted"))
    result = evaluator(
        inputs={"question": "q", "context": "c", "case_id": "rag-x"},
        outputs="an answer",
        reference_outputs={"answer": "a reference"},
    )
    assert result == {"key": "groundedness", "score": 4, "comment": "quoted"}


def record(
    agent: str = "researcher",
    *,
    passed: bool = True,
    case_type: str = "normal",
    platform: str = "linkedin",
    split: str = "dev",
    violations: int = 0,
    events: tuple[bool, ...] = (True,),
) -> RunRecord:
    return RunRecord(
        agent=agent,
        case_id="X01",
        split=split,
        platform=platform,
        case_type=case_type,
        passed=passed,
        first_pass=passed,
        constraints_passed=passed,
        prohibited_violations=violations,
        tool_events=events,
    )


def test_report_has_every_required_metric_and_samples() -> None:
    records = [record(agent) for agent in AGENT_TARGETS]
    records.append(record("end-to-end"))
    report = build_report(records)

    assert report["label"] == "fixture self-test"
    for agent in AGENT_TARGETS:
        data = report["agents"][agent]
        assert {"task_success", "first_pass", "final_pass", "constraint_compliance"} <= set(data)
        assert data["samples"]["total"] == 1
    assert report["end_to_end"]["task_success"].denominator == 1
    assert report["platforms"]["linkedin"]["samples"] == 7
    assert report["tool_success"].denominator == 8
    assert report["samples"] == {"agents": 7, "end_to_end": 1, "total": 8}


def test_end_to_end_rate_is_never_averaged_from_agents() -> None:
    # Every agent passes, no end-to-end run exists: there is no e2e rate.
    report = build_report([record(agent) for agent in AGENT_TARGETS])
    assert report["end_to_end"]["task_success"].value is None
    assert report["end_to_end"]["task_success"].passed is False

    # Every agent fails but the end-to-end run passes: e2e is 100%.
    report = build_report(
        [record(agent, passed=False) for agent in AGENT_TARGETS]
        + [record("end-to-end", passed=True)]
    )
    assert report["end_to_end"]["task_success"].value == 1.0


def test_targets_match_the_brief() -> None:
    assert AGENT_TARGETS["researcher"] == 0.85
    assert AGENT_TARGETS["hook-writer"] == 0.85
    assert AGENT_TARGETS["script-writer"] == 0.85
    assert AGENT_TARGETS["designer"] == 0.80
    assert AGENT_TARGETS["analyst"] == 0.90
    assert AGENT_TARGETS["manager"] == 0.90
    assert AGENT_TARGETS["publisher"] == 0.90


def test_tool_success_and_negative_handling() -> None:
    records = [
        record("researcher", events=(True, True, False)),
        record("publisher", case_type="tool_failure", passed=False, events=(False,)),
        record("publisher", case_type="prompt_injection", passed=True, events=(True,)),
    ]
    report = build_report(records)
    assert report["tool_success"].numerator == 3
    assert report["tool_success"].denominator == 5
    assert report["negative_case_handling"].numerator == 1
    assert report["negative_case_handling"].denominator == 2


def test_prohibited_terms_are_counted_not_averaged() -> None:
    report = build_report([record(violations=2)])
    assert report["prohibited_violations"]["count"] == 2
    assert report["prohibited_violations"]["passed"] is False


def test_unknown_agent_or_split_is_rejected() -> None:
    with pytest.raises(ValueError):
        build_report([record("wizard")])
    with pytest.raises(ValueError):
        build_report([record(split="test")])


def test_report_renders_plain_text() -> None:
    text = format_report(build_report([record(agent) for agent in AGENT_TARGETS]))
    assert "End-to-end" in text
    assert "never averaged" in text
    assert "Samples:" in text
