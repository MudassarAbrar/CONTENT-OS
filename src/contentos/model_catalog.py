"""Read OmniRoute's OpenAI-compatible catalogue and inspect model metadata.

The filter is kept separate from the command-line script so it can be unit
tested offline against a small fixture instead of the live API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from contentos.settings import env_str

# OmniRoute's model IDs are returned by its compatible /v1/models endpoint.
MODELS_URL = (
    (env_str("OMNIROUTE_BASE_URL", "http://localhost:20128/v1") or "")
    .rstrip("/")
    + "/models"
)
_EXCLUDED_PREFIXES = ("~", "openrouter/")


@dataclass(frozen=True)
class CatalogModel:
    """The subset of a model catalogue record that CONTENT OS cares about."""

    id: str
    name: str
    context_length: int
    prompt_price: str
    completion_price: str
    supported_parameters: frozenset[str]
    input_modalities: tuple[str, ...]
    output_modalities: tuple[str, ...]

    @property
    def supports_tools(self) -> bool:
        return "tools" in self.supported_parameters

    @property
    def supports_structured_output(self) -> bool:
        return bool(
            {"structured_outputs", "response_format"} & self.supported_parameters
        )

    @property
    def supports_images(self) -> bool:
        return "image" in self.input_modalities

    @property
    def is_free(self) -> bool:
        return _is_zero(self.prompt_price) and _is_zero(self.completion_price)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly summary for the command-line script."""
        return {
            "id": self.id,
            "name": self.name,
            "context_length": self.context_length,
            "prompt_price": self.prompt_price,
            "completion_price": self.completion_price,
            "supports_tools": self.supports_tools,
            "supports_structured_output": self.supports_structured_output,
            "supports_images": self.supports_images,
            "supported_parameters": sorted(self.supported_parameters),
            "input_modalities": list(self.input_modalities),
            "output_modalities": list(self.output_modalities),
        }


def _is_zero(price: Any) -> bool:
    try:
        return float(price) == 0.0
    except (TypeError, ValueError):
        return False


def _as_model(record: Mapping[str, Any]) -> CatalogModel | None:
    model_id = record.get("id")
    if not isinstance(model_id, str) or not model_id:
        return None

    pricing = record.get("pricing") or {}
    architecture = record.get("architecture") or {}
    parameters = record.get("supported_parameters") or []

    return CatalogModel(
        id=model_id,
        name=str(record.get("name") or model_id),
        context_length=int(record.get("context_length") or 0),
        prompt_price=str(pricing.get("prompt", "")),
        completion_price=str(pricing.get("completion", "")),
        supported_parameters=frozenset(str(item) for item in parameters),
        input_modalities=tuple(str(item) for item in architecture.get("input_modalities") or ()),
        output_modalities=tuple(str(item) for item in architecture.get("output_modalities") or ()),
    )


def available_model_ids(records: Iterable[Mapping[str, Any]]) -> list[str]:
    """Return unique, sorted model IDs from an OpenAI-compatible catalogue."""
    return sorted(
        {
            model_id
            for record in records
            if isinstance((model_id := record.get("id")), str) and model_id
        }
    )


def select_free_models(records: Iterable[Mapping[str, Any]]) -> list[CatalogModel]:
    """Return free, text-output models that support tools and structured output.

    All three are required: agents need tool calling, evaluators need parseable
    structured output, and a chat model must produce text.
    """
    selected: list[CatalogModel] = []
    for record in records:
        model = _as_model(record)
        if model is None:
            continue
        if model.id.startswith(_EXCLUDED_PREFIXES):
            continue
        if not model.is_free:
            continue
        if not model.supports_tools:
            continue
        if not model.supports_structured_output:
            continue
        if "text" not in model.output_modalities:
            continue
        selected.append(model)
    return sorted(selected, key=lambda item: item.id)


def select_vision_models(records: Iterable[Mapping[str, Any]]) -> list[CatalogModel]:
    """Return free text models that accept image input (for MODEL_VISION)."""
    return [model for model in select_free_models(records) if model.supports_images]
