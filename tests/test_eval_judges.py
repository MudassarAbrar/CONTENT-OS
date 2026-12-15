"""Judge wiring: prompts load, braces survive, kwargs reach openevals."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from contentos.evals.judges import (
    JUDGE_CRITERIA,
    RAG_CRITERIA,
    JudgeError,
    criteria_for,
    make_agent_judge,
    make_end_to_end_judge,
    make_rag_judge,
    render_prompt,
)
from contentos.evals.prompts import (
    PromptError,
    agent_prompt,
    helper_prompt,
    judge_prompt,
    load_agent_prompts,
    load_helper_prompts,
    load_judge_prompts,
    render_agent_prompt,
)


def test_every_judge_prompt_loads() -> None:
    prompts = load_judge_prompts()
    assert set(prompts) == {
        "researcher",
        "hook-writer",
        "script-writer",
        "designer",
        "analyst",
        "manager",
        "publisher",
        "end-to-end",
        "rag",
    }
    for body in prompts.values():
        assert "Return JSON" in body


def test_unknown_prompt_key_raises() -> None:
    with pytest.raises(PromptError):
        judge_prompt("wizard")


def test_all_role_prompts_load_and_render_without_placeholders() -> None:
    prompts = load_agent_prompts()
    roles = {
        "manager",
        "researcher",
        "hook-writer",
        "script-writer",
        "designer",
        "analyst",
        "publisher",
    }

    assert roles <= set(prompts)
    for role in roles:
        rendered = render_agent_prompt(role)
        assert "SHARED RULES" in rendered
        assert re.search(r"\{[a-z_][a-z0-9_]*\}", rendered) is None
    assert "write_todos" not in render_agent_prompt("manager")
    assert "generate_background" not in render_agent_prompt("designer")
    assert "PublishDraft" in render_agent_prompt("publisher")


def test_helper_prompts_are_registered() -> None:
    prompts = load_helper_prompts()
    expected = {
        "entry-router",
        "memory-extractor",
        "conversation-summarizer",
        "input-guardrail",
        "output-guardrail",
    }
    assert expected <= set(prompts)
    assert helper_prompt("output-guardrail").startswith(
        "Final check before the creator sees this package"
    )


def test_unknown_agent_prompt_key_raises() -> None:
    with pytest.raises(PromptError):
        agent_prompt("general-purpose")


def test_unknown_agent_criteria_raises() -> None:
    with pytest.raises(JudgeError):
        criteria_for("wizard")


def test_render_replaces_values_and_keeps_json_braces() -> None:
    rendered = render_prompt(
        "text {brief} then {\"scores\": {}} and {candidate}",
        {"brief": "B", "candidate": "C"},
    )
    assert rendered == 'text B then {"scores": {}} and C'


def test_render_reports_a_missing_value() -> None:
    with pytest.raises(JudgeError):
        render_prompt("hello {brief}", {})


def test_criteria_are_keyed_by_exact_names() -> None:
    assert JUDGE_CRITERIA["end-to-end"] == (
        "terminal_state",
        "gate_compliance",
        "approval_safety",
        "failure_handling",
        "feedback_application",
    )
    assert RAG_CRITERIA == (
        "correctness",
        "relevance",
        "groundedness",
        "retrieval_relevance",
    )
    for criteria in JUDGE_CRITERIA.values():
        assert len(criteria) == len(set(criteria))


class FakeScorer:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return {"scores": {}, "reasons": {}, "pass": True}


def capture_create(monkeypatch, reply=None):
    captured: dict = {}
    scorer = FakeScorer()

    def fake_create_llm_as_judge(*, prompt, judge, feedback_key, output_schema):
        captured["prompt"] = prompt
        captured["judge"] = judge
        captured["feedback_key"] = feedback_key
        captured["schema"] = output_schema
        captured["scorer"] = scorer
        return scorer

    monkeypatch.setattr(
        "openevals.llm.create_llm_as_judge", fake_create_llm_as_judge
    )
    return captured


def context():
    return SimpleNamespace(
        inputs={"platform": "linkedin", "topic": "documentation"},
        reference_outputs={"max_words": 120},
        fixtures={"profile": {"max_chars": 2900}},
    )


def rubric():
    return SimpleNamespace(
        criteria=JUDGE_CRITERIA["hook-writer"],
        min_score=4,
        brief="A short brief",
        evidence="Frozen evidence",
    )


def test_agent_judge_reads_outputs_and_passes_context(monkeypatch) -> None:
    captured = capture_create(monkeypatch)
    judge = make_agent_judge("hook-writer", judge_model=object())

    assert captured["feedback_key"] == "hook-writer"
    assert captured["schema"]["required"] == ["scores", "reasons", "pass"]

    output = {"candidates": [{"text": "A candidate hook"}]}
    judge(
        output=output,
        rubric=rubric(),
        code_results=[],
        context=context(),
    )

    # The prompt callable must read the candidate from ``outputs``.
    messages = captured["prompt"](
        inputs=context().inputs,
        outputs=output,
        reference_outputs=context().reference_outputs,
        rubric=rubric(),
        context=context(),
        code_results=[],
    )
    assert messages[0]["role"] == "user"
    assert "A candidate hook" in messages[0]["content"]
    assert '"scores": {}' in messages[0]["content"]

    call = captured["scorer"].calls[-1]
    assert call["inputs"] == context().inputs
    assert call["outputs"] is output
    assert call["reference_outputs"] == context().reference_outputs
    assert call["code_results"] == []


def test_end_to_end_judge_prompt_includes_the_trace(monkeypatch) -> None:
    captured = capture_create(monkeypatch)
    judge = make_end_to_end_judge(judge_model=object())
    trace = {"terminal_state": "published", "duplicates": 0}
    judge(output=trace, rubric=rubric(), code_results=[], context=context())

    messages = captured["prompt"](
        outputs=trace,
        inputs=context().inputs,
        reference_outputs=context().reference_outputs,
        rubric=rubric(),
        context=context(),
        code_results=[],
    )
    assert "terminal_state" in messages[0]["content"]
    assert "feedback_application" in messages[0]["content"]


def test_rag_judge_sends_criterion_and_answer(monkeypatch) -> None:
    captured = capture_create(monkeypatch)
    judge = make_rag_judge("groundedness", judge_model=object())
    assert captured["schema"]["required"] == ["score", "reason"]
    judge(
        question="q",
        reference="r",
        context="c",
        answer="a",
    )
    call = captured["scorer"].calls[-1]
    assert call["criterion"] == "groundedness"
    assert call["answer"] == "a"

    messages = captured["prompt"](
        criterion="groundedness",
        question="q",
        reference="r",
        context="c",
        answer="a",
    )
    assert "groundedness" in messages[0]["content"]
    assert "Return JSON" in messages[0]["content"]


def test_unknown_rag_criterion_raises() -> None:
    with pytest.raises(JudgeError):
        make_rag_judge("vibes")
