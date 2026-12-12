"""A deterministic fake chat model for offline unit tests.

Tests should never need an API key or a network connection.  ``FakeChatModel``
returns scripted ``AIMessage`` objects in order, records the messages it saw, and
raises when the script runs out so an unexpected extra model call is visible.
"""

from __future__ import annotations

from typing import Any, Sequence

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class FakeModelExhausted(RuntimeError):
    """Raised when a test invokes the fake model more times than scripted."""


class FakeChatModel(BaseChatModel):
    """A scripted chat model with no network access.

    Example:
        ```python
        model = FakeChatModel.from_texts("first reply", "second reply")
        reply = model.invoke("hello")
        assert reply.text == "first reply"
        assert model.calls[0][0].content == "hello"
        ```
    """

    responses: list[AIMessage] = Field(default_factory=list)
    calls: list[list[BaseMessage]] = Field(default_factory=list)
    index: int = 0
    loop: bool = False

    @classmethod
    def from_texts(cls, *texts: str, **kwargs: Any) -> "FakeChatModel":
        """Build a fake model from plain reply strings."""
        return cls(
            responses=[AIMessage(content=text) for text in texts],
            **kwargs,
        )

    @property
    def _llm_type(self) -> str:
        return "contentos-fake-chat-model"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if not self.responses:
            msg = "FakeChatModel has no scripted responses"
            raise FakeModelExhausted(msg)

        self.calls.append(list(messages))

        if self.index >= len(self.responses):
            if not self.loop:
                msg = (
                    "FakeChatModel script exhausted after "
                    f"{len(self.responses)} response(s); "
                    f"call {len(self.calls)} was not scripted"
                )
                raise FakeModelExhausted(msg)
            self.index = 0

        response = self.responses[self.index]
        self.index += 1
        return ChatResult(generations=[ChatGeneration(message=response)])


def fake_ai(
    text: str = "",
    *,
    tool_calls: Sequence[dict[str, Any]] | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost: float | None = None,
    model_name: str | None = None,
) -> AIMessage:
    """Build an ``AIMessage`` with optional tool calls, usage and cost metadata."""
    usage = None
    if input_tokens is not None or output_tokens is not None:
        usage = {
            "input_tokens": input_tokens or 0,
            "output_tokens": output_tokens or 0,
            "total_tokens": (input_tokens or 0) + (output_tokens or 0),
        }
    metadata: dict[str, Any] = {}
    if cost is not None:
        metadata["cost"] = cost
    if model_name is not None:
        metadata["model_name"] = model_name
    return AIMessage(
        content=text,
        tool_calls=list(tool_calls or []),
        usage_metadata=usage,
        response_metadata=metadata,
    )
