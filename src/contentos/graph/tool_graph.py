"""A small LangGraph that proves the tools work with the real v1 API.

The graph is deliberately minimal: one model node, one ``ToolNode``, and
``tools_condition`` deciding whether to run tools or stop.  It is not an agent
architecture for CONTENT OS; it is the harness used to test tool schemas,
routing, error handling and output guards.

``ScriptedToolModel`` exists so tests and the demo can exercise the graph
without a network call.  Production agents use ``get_model(...)`` and the same
``tools_for_agent(...)`` allowlist.
"""

from __future__ import annotations

from typing import Any, Sequence

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from langgraph.graph import END, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import Field

from contentos.tools.errors import crash_tool_message
from contentos.tools.output_checks import guard_tool_result


class ScriptedToolModel(BaseChatModel):
    """A deterministic chat model that can emit scripted tool calls."""

    replies: list[AIMessage] = Field(default_factory=list)
    bound_tool_names: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "contentos-scripted-tool-model"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> "ScriptedToolModel":
        del tool_choice, kwargs
        self.bound_tool_names = [
            tool.name if isinstance(tool, BaseTool) else str(tool) for tool in tools
        ]
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        del messages, stop, run_manager, kwargs
        if not self.replies:
            raise RuntimeError("scripted model ran out of replies")
        return ChatResult(generations=[ChatGeneration(message=self.replies.pop(0))])

    @classmethod
    def from_calls(
        cls,
        calls: Sequence[dict[str, Any]],
        *,
        final_text: str = "done",
    ) -> "ScriptedToolModel":
        """Build one tool-call turn per entry, followed by a final text turn."""
        replies: list[AIMessage] = []
        for index, call in enumerate(calls):
            replies.append(
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": call["name"],
                            "args": dict(call.get("args") or {}),
                            "id": call.get("id") or f"call-{index + 1}",
                        }
                    ],
                )
            )
        replies.append(AIMessage(content=final_text))
        return cls(replies=replies)


def _guard(request: Any, execute: Any) -> ToolMessage:
    message = execute(request)
    tool_call = getattr(request, "tool_call", {}) or {}
    return guard_tool_result(
        str(tool_call.get("name") or ""),
        dict(tool_call.get("args") or {}),
        message,
    )


def build_tool_graph(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    *,
    max_steps: int = 4,
) -> Any:
    """Compile the model -> tools -> model loop with a bounded step budget."""
    if max_steps < 1:
        raise ValueError("max_steps must be at least 1")
    selected = list(tools)
    if not selected:
        raise ValueError("build_tool_graph needs at least one tool")

    tool_node = ToolNode(
        selected,
        handle_tool_errors=crash_tool_message,
        wrap_tool_call=_guard,
    )

    def call_model(state: MessagesState) -> dict[str, list[BaseMessage]]:
        bound = model.bind_tools(selected)
        reply = bound.invoke(state["messages"])
        return {"messages": [reply]}

    builder = StateGraph(MessagesState)
    builder.add_node("model", call_model)
    builder.add_node("tools", tool_node)
    builder.set_entry_point("model")
    builder.add_conditional_edges(
        "model",
        tools_condition,
        {"tools": "tools", END: END},
    )
    builder.add_edge("tools", "model")
    compiled = builder.compile()
    # One model turn plus one tool turn per step; the +1 allows the final reply.
    return compiled.with_config({"recursion_limit": max_steps * 2 + 1})
