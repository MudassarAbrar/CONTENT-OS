"""Model-facing CONTENT OS tools and their allowlists.

Import the ``@tool`` objects from :mod:`contentos.tools.allowlists` when binding
a model, so the allowlist is applied before the model sees a schema.
"""

from contentos.tools.allowlists import (
    AGENT_TOOL_NAMES,
    MODEL_TOOLS,
    TOOL_REGISTRY,
    AllowlistError,
    assert_subset,
    tool_names_for_agent,
    tools_for_agent,
)
from contentos.tools.content import (
    calculate_rate,
    judge_quality,
    render_template,
    validate_caption,
    validate_hook,
    validate_image,
    validate_sources,
)
from contentos.tools.errors import ToolError, crash_tool_message, fail, ok
from contentos.tools.output_checks import check_registry_complete, check_tool_output
from contentos.tools.publish import publish_or_simulate
from contentos.tools.web import fetch_source, search_topic

__all__ = [
    "AGENT_TOOL_NAMES",
    "MODEL_TOOLS",
    "TOOL_REGISTRY",
    "AllowlistError",
    "ToolError",
    "assert_subset",
    "calculate_rate",
    "check_registry_complete",
    "check_tool_output",
    "crash_tool_message",
    "fail",
    "fetch_source",
    "judge_quality",
    "ok",
    "publish_or_simulate",
    "render_template",
    "search_topic",
    "tool_names_for_agent",
    "tools_for_agent",
    "validate_caption",
    "validate_hook",
    "validate_image",
    "validate_sources",
]
