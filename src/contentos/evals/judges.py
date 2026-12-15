"""LLM judges built with ``openevals``.

The prompts come from ``DOCS/SYSTEM_PROMPTS.md``.  The judge model is always the
separate ``judge`` role, never the strong/creative model.  Live judges are opt-in
because the free tier has a small daily budget; tests use ``ScriptedJudge`` or a
scripted RAG callable.

``openevals`` 0.2.6 passes ``inputs``, ``outputs`` and ``reference_outputs`` to a
callable prompt, and passes any extra keyword arguments through untouched.  The
gate therefore adds ``rubric``, ``context`` and ``code_results`` itself.
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping

from contentos.evals.prompts import judge_prompt
from contentos.llm import provider_credentials_available

_PLACEHOLDER_RE = re.compile(r"\{([a-z_][a-z0-9_]*)\}")

JUDGE_CRITERIA: dict[str, tuple[str, ...]] = {
    "researcher": (
        "relevance",
        "evidence_consistency",
        "source_credibility",
        "usefulness_of_ideas",
    ),
    "hook-writer": ("relevance", "clarity", "tone"),
    "script-writer": (
        "relevance",
        "tone",
        "factual_consistency",
        "cta_quality",
        "hashtag_relevance",
    ),
    "designer": ("readability", "relevance_to_caption", "brand_fit", "composition"),
    "analyst": (
        "interpretation_accuracy",
        "evidence_linkage",
        "actionability",
        "honesty_about_limitations",
    ),
    "manager": (
        "plan_completeness",
        "dependency_correctness",
        "use_of_feedback",
        "clarity_of_rationale",
    ),
    "publisher": ("faithfulness", "status_accuracy", "error_clarity"),
    "end-to-end": (
        "terminal_state",
        "gate_compliance",
        "approval_safety",
        "failure_handling",
        "feedback_application",
    ),
}

RAG_CRITERIA: tuple[str, ...] = (
    "correctness",
    "relevance",
    "groundedness",
    "retrieval_relevance",
)


class JudgeError(RuntimeError):
    """Raised when a judge prompt or judge configuration cannot be used."""


def criteria_for(agent: str) -> tuple[str, ...]:
    key = str(agent or "").strip().replace("_", "-")
    try:
        return JUDGE_CRITERIA[key]
    except KeyError as exc:
        raise JudgeError(f"no judge criteria for {agent!r}") from exc


def live_judge_available() -> bool:
    return provider_credentials_available()


def render_prompt(template: str, values: Mapping[str, Any]) -> str:
    """Replace known ``{placeholder}`` tokens only.

    The judge prompts end with a JSON example such as ``{"scores": {}}``.  A
    normal ``str.format`` would try to treat that as a field and crash, so this
    replaces only the keys we supply and leaves every other brace untouched.
    """
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    missing = sorted(set(_PLACEHOLDER_RE.findall(rendered)))
    if missing:
        raise JudgeError(f"missing judge prompt value(s): {missing}")
    return rendered


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _candidate(output: Any) -> str:
    return output if isinstance(output, str) else _json(output)


JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "scores": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 1, "maximum": 5},
        },
        "reasons": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
        "pass": {"type": "boolean"},
        "fix_instructions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["scores", "reasons", "pass"],
}

RAG_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "score": {"type": "integer", "minimum": 1, "maximum": 5},
        "reason": {"type": "string"},
    },
    "required": ["score", "reason"],
}


def _judge_model() -> Any:
    if not live_judge_available():
        from contentos.llm import provider_api_key_env

        raise JudgeError(f"{provider_api_key_env()} is empty; live judges are disabled")
    from contentos.llm import get_model

    return get_model("judge")


def make_agent_judge(
    agent: str,
    *,
    judge_model: Any | None = None,
    prompt_key: str | None = None,
) -> Any:
    """Return a judge callable for one agent, ready for ``run_gate``."""
    from openevals.llm import create_llm_as_judge

    template = judge_prompt(prompt_key or agent)

    def build_prompt(
        *,
        inputs: Any = None,
        outputs: Any = None,
        reference_outputs: Any = None,
        rubric: Any,
        context: Any,
        code_results: Any,
        **kwargs: Any,
    ) -> list[dict[str, str]]:
        values = {
            "brief": rubric.brief or _json(context.inputs),
            "platform_profile": context.fixtures.get(
                "profile", context.inputs.get("profile_version", "")
            ),
            "evidence": rubric.evidence
            or _json(
                {
                    "fixtures": context.fixtures,
                    "reference_outputs": context.reference_outputs,
                }
            ),
            "candidate": _candidate(outputs),
            "check_results": _json(
                [result.as_dict() for result in code_results]
            ),
        }
        return [{"role": "user", "content": render_prompt(template, values)}]

    scorer = create_llm_as_judge(
        prompt=build_prompt,
        judge=judge_model or _judge_model(),
        feedback_key=agent,
        output_schema=JUDGE_SCHEMA,
    )

    def judge(*, output: Any, rubric: Any, code_results: Any, context: Any) -> Mapping[str, Any]:
        # ``openevals`` returns the raw structured dict when output_schema is set.
        return scorer(
            inputs=dict(context.inputs),
            outputs=output,
            reference_outputs=dict(context.reference_outputs),
            rubric=rubric,
            context=context,
            code_results=list(code_results),
        )

    judge.__name__ = f"{agent}_judge"
    return judge


def make_end_to_end_judge(*, judge_model: Any | None = None) -> Any:
    from openevals.llm import create_llm_as_judge

    template = judge_prompt("end-to-end")

    def build_prompt(
        *,
        inputs: Any = None,
        outputs: Any = None,
        reference_outputs: Any = None,
        rubric: Any,
        context: Any,
        code_results: Any,
        **kwargs: Any,
    ) -> list[dict[str, str]]:
        values = {
            "scenario": _json(
                {
                    "inputs": context.inputs,
                    "expected": context.reference_outputs,
                }
            ),
            "trace": _candidate(outputs),
            "check_results": _json(
                [result.as_dict() for result in code_results]
            ),
        }
        return [{"role": "user", "content": render_prompt(template, values)}]

    scorer = create_llm_as_judge(
        prompt=build_prompt,
        judge=judge_model or _judge_model(),
        feedback_key="end-to-end",
        output_schema=JUDGE_SCHEMA,
    )

    def judge(*, output: Any, rubric: Any, code_results: Any, context: Any) -> Mapping[str, Any]:
        return scorer(
            inputs=dict(context.inputs),
            outputs=output,
            reference_outputs=dict(context.reference_outputs),
            rubric=rubric,
            context=context,
            code_results=list(code_results),
        )

    judge.__name__ = "end_to_end_judge"
    return judge


def make_rag_judge(criterion: str, *, judge_model: Any | None = None) -> Any:
    """One-call RAG judge for correctness, relevance, groundedness or retrieval."""
    from openevals.llm import create_llm_as_judge

    if criterion not in RAG_CRITERIA:
        raise JudgeError(
            f"unknown RAG criterion {criterion!r}; choose from {list(RAG_CRITERIA)}"
        )
    template = judge_prompt("rag")

    def build_prompt(
        *,
        inputs: Any = None,
        outputs: Any = None,
        reference_outputs: Any = None,
        criterion: str,
        question: str,
        reference: str,
        context: str,
        answer: str,
        **kwargs: Any,
    ) -> list[dict[str, str]]:
        values = {
            "criterion": criterion,
            "question": question,
            "reference": reference,
            "context": context,
            "answer": answer,
        }
        return [{"role": "user", "content": render_prompt(template, values)}]

    scorer = create_llm_as_judge(
        prompt=build_prompt,
        judge=judge_model or _judge_model(),
        feedback_key=criterion,
        output_schema=RAG_SCHEMA,
    )

    def judge(
        *, question: str, reference: str, context: str, answer: str
    ) -> Mapping[str, Any]:
        return scorer(
            inputs={"question": question},
            outputs=answer,
            reference_outputs=reference,
            criterion=criterion,
            question=question,
            reference=reference,
            context=context,
            answer=answer,
        )

    judge.__name__ = f"rag_{criterion}_judge"
    return judge
