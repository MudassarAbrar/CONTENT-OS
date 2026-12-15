"""``build_agent(role)``: the one place where a CONTENT OS agent is assembled.

Every model-driven role gets the same safety shell, with a small number of
role-specific additions (to-do list, summarisation, human approval).  The shell
is deliberately ordered:

* ``OutputGuardMiddleware`` is first in the list so its ``after_agent`` hook runs
  *last* (after-hooks execute in reverse order), after every other guard.
* ``input_guard`` then runs before the agent starts.
* Tool middleware wraps the actual call, and the model middleware bounds retries,
  fallbacks and calls.

The real publishing path is not here.  The Publisher role has no tools; public
publishing stays in fixed code behind a hash-bound approval.
"""

from __future__ import annotations

from typing import Any, Sequence

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ClearToolUsesEdit,
    ContextEditingMiddleware,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ModelFallbackMiddleware,
    ModelRetryMiddleware,
    PIIMiddleware,
    SummarizationMiddleware,
    TodoListMiddleware,
    ToolCallLimitMiddleware,
    ToolErrorMiddleware,
    ToolRetryMiddleware,
)
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver

from contentos.agents.guardrails import (
    AgentContext,
    ExternalContentMiddleware,
    OutputChecker,
    OutputGuardMiddleware,
    external_content_guard,
    input_guard,
    make_dynamic_prompt,
)
from contentos.agents.policy import RolePolicy, canonical_role, policy_for
from contentos.contracts import AGENT_CONTRACTS
from contentos.evals.prompts import render_agent_prompt
from contentos.llm import get_model
from contentos.memory.tools import tools_for_memory
from contentos.settings import env_bool
from contentos.tools.allowlists import assert_subset, tools_for_agent

_UNSET = object()

#: A model string or instance, as accepted by ``create_agent``.
ModelLike = Any


def _tool_error_content(exc: Exception, request: Any) -> str:
    """Return a safe error ToolMessage body; never echo the raw exception."""
    tool_call = getattr(request, "tool_call", {}) or {}
    name = str(tool_call.get("name") or "tool")
    return (
        '{"ok": false, "error": {"code": "tool_error", "message": "'
        f"{name} failed with {type(exc).__name__}; retry with corrected arguments"
        '", "retryable": false, "details": {}}}'
    )


def _fallback_models(explicit: Sequence[ModelLike] | None) -> tuple[ModelLike, ...]:
    """Use explicit fakes in tests, otherwise the configured fallback role."""
    if explicit is not None:
        return tuple(explicit)
    from contentos.llm import configured_models

    configured = configured_models()
    if configured.get("fallback"):
        return (get_model("fallback"),)
    return ()


def _reasoning(policy: RolePolicy, enabled: bool | None) -> dict[str, Any] | None:
    if not policy.reasoning_effort:
        return None
    use_it = env_bool("LLM_REASONING_ENABLED", False) if enabled is None else enabled
    if not use_it:
        return None
    return {"effort": policy.reasoning_effort}


def _build_middleware(
    policy: RolePolicy,
    *,
    model: ModelLike,
    fallback_models: Sequence[ModelLike],
    output_checker: OutputChecker | None,
    include_hitl: bool,
    memory: bool = True,
    base_prompt: str | None = None,
) -> list[Any]:
    """Assemble the safety shell for one role, in execution-aware order."""
    middleware: list[Any] = [
        # First in the list, therefore the last after_agent hook to run.
        OutputGuardMiddleware(role=policy.role, checker=output_checker),
        input_guard,
    ]

    for pii_type in ("email", "credit_card", "ip"):
        middleware.append(
            PIIMiddleware(
                pii_type,
                strategy="redact",
                apply_to_input=True,
                apply_to_output=True,
                apply_to_tool_results=True,
            )
        )

    middleware.append(ExternalContentMiddleware())
    if include_hitl and policy.hitl_tools:
        middleware.append(
            HumanInTheLoopMiddleware(
                interrupt_on={name: True for name in policy.hitl_tools},
                description_prefix=f"{policy.role} requires human approval",
            )
        )

    if policy.tools:
        middleware.append(ToolErrorMiddleware(_tool_error_content))
        if policy.retry_tools:
            middleware.append(
                ToolRetryMiddleware(
                    max_retries=1,
                    on_failure="error",
                    initial_delay=0.0,
                    max_delay=0.0,
                    jitter=False,
                )
            )

    if policy.summarize:
        middleware.append(
            SummarizationMiddleware(
                model=model,
                trigger=("tokens", 60_000),
                keep=("messages", 20),
            )
        )
    if policy.context_edit:
        middleware.append(
            ContextEditingMiddleware(
                edits=[ClearToolUsesEdit(trigger=40_000, keep=5)]
            )
        )
    if policy.todo:
        middleware.append(TodoListMiddleware())

    # Fallback is outside retry: retry tries the primary, raises after its
    # budget, and fallback then switches model. If fallback were inside,
    # retry's "continue" result would hide the primary failure.
    if fallback_models:
        middleware.append(ModelFallbackMiddleware(*fallback_models))
    middleware.append(
        ModelRetryMiddleware(
            max_retries=2,
            initial_delay=0.0,
            max_delay=0.0,
            jitter=False,
            on_failure="error",
        )
    )

    middleware.append(
        ModelCallLimitMiddleware(
            run_limit=policy.model_limit,
            exit_behavior="end",
        )
    )
    if policy.tool_limit:
        middleware.append(
            ToolCallLimitMiddleware(
                run_limit=policy.tool_limit,
                exit_behavior="continue",
            )
        )
        for name, limit in policy.per_tool_limits:
            middleware.append(
                ToolCallLimitMiddleware(
                    tool_name=name,
                    run_limit=limit,
                    exit_behavior="continue",
                )
            )

    # These run before each model call / build the prompt for each call.
    middleware.append(external_content_guard)
    middleware.append(
        make_dynamic_prompt(
            policy.role,
            base_prompt or policy.prompt,
            memory=memory,
        )
    )
    return middleware


def build_agent(
    role: str,
    *,
    model: ModelLike | None = None,
    tools: Sequence[BaseTool] | None = None,
    fallback_models: Sequence[ModelLike] | None = None,
    checkpointer: Any | None = None,
    store: Any | None = None,
    context_schema: type | None = AgentContext,
    system_prompt: str | None = None,
    response_format: Any = _UNSET,
    output_checker: OutputChecker | None = None,
    reasoning_enabled: bool | None = None,
    include_hitl: bool = True,
    include_memory: bool = True,
    extra_middleware: Sequence[Any] = (),
) -> Any:
    """Build one role's agent around ``create_agent``.

    Args:
        role: manager, researcher, hook-writer, script-writer, designer,
            analyst or publisher.
        model: optional model instance/string; production uses the policy tier.
        tools: optional tool list, validated against the role allowlist.
        fallback_models: optional fallback models; defaults to MODEL_FALLBACK.
        checkpointer: needed by human-in-the-loop; an in-memory saver is used
            automatically for a role with an irreversible tool.
        store: optional LangGraph store.
        context_schema: runtime context type; user_id/platform come from here,
            never from a model argument.
        system_prompt: optional override for the base prompt.
        response_format: contract model by default; pass ``None`` to disable
            structured output (offline scripted models usually need this).
        output_checker: injectable model-based output check for tests/demo.
        reasoning_enabled: override ``LLM_REASONING_ENABLED`` for planning roles.
        include_hitl: disable only in tests that do not exercise approval.
        include_memory: add the two memory tools and the memory prompt block
            when a store is supplied.  The Publisher never gets memory tools.
        extra_middleware: additional middleware inserted before the output guard
            is not possible; they are appended after the standard shell.
    """
    role = canonical_role(role)
    policy = policy_for(role)
    active_prompt = system_prompt or render_agent_prompt(role)
    selected_model = model or get_model(
        policy.model_role,
        reasoning=_reasoning(policy, reasoning_enabled),
    )

    if tools is None:
        selected_tools = list(tools_for_agent(role))
    else:
        selected_tools = list(tools)
        assert_subset(selected_tools, role)

    # Memory tools are cross-cutting, so they are added after the role's
    # allowlist check.  They still use the runtime's user_id, never a model arg.
    if include_memory and store is not None:
        selected_tools.extend(tools_for_memory(role))

    fallback = _fallback_models(fallback_models)
    active_checkpointer = checkpointer
    if include_hitl and policy.hitl_tools and active_checkpointer is None:
        active_checkpointer = InMemorySaver()

    middleware = _build_middleware(
        policy,
        model=selected_model,
        fallback_models=fallback,
        output_checker=output_checker,
        include_hitl=include_hitl,
        memory=include_memory,
        base_prompt=active_prompt,
    )
    middleware.extend(extra_middleware)

    if response_format is _UNSET:
        response_format = AGENT_CONTRACTS.get(role)

    return create_agent(
        selected_model,
        tools=selected_tools,
        system_prompt=active_prompt,
        response_format=response_format,
        middleware=middleware,
        context_schema=context_schema,
        checkpointer=active_checkpointer,
        store=store,
        name=role,
    )


__all__ = ["build_agent"]
