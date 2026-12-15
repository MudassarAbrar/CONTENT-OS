from __future__ import annotations

from contentos.model_catalog import (
    available_model_ids,
    select_free_models,
    select_vision_models,
)


def record(
    model_id: str,
    *,
    prompt: str = "0",
    completion: str = "0",
    parameters: list[str] | None = None,
    inputs: list[str] | None = None,
    outputs: list[str] | None = None,
    context: int = 1000,
) -> dict:
    return {
        "id": model_id,
        "name": model_id,
        "context_length": context,
        "pricing": {"prompt": prompt, "completion": completion},
        "supported_parameters": parameters if parameters is not None else ["tools", "structured_outputs"],
        "architecture": {
            "input_modalities": inputs if inputs is not None else ["text"],
            "output_modalities": outputs if outputs is not None else ["text"],
        },
    }


def test_selects_only_free_tool_and_structured_output_models() -> None:
    records = [
        record("z/good-structured"),
        record("a/good-response-format", parameters=["tools", "response_format"]),
        record("paid/model", prompt="0.000001", completion="0.000002"),
        record("no/tools", parameters=["response_format"]),
        record("no/structured", parameters=["tools"]),
        record("image/only", outputs=["image"]),
        record("missing/pricing", prompt="", completion=""),
        record("openrouter/free"),
        record("~floating/latest"),
    ]
    selected = select_free_models(records)
    assert [model.id for model in selected] == ["a/good-response-format", "z/good-structured"]


def test_vision_list_requires_image_input() -> None:
    records = [
        record("text/only"),
        record("vision/good", inputs=["text", "image"]),
        record("vision/no-structured", inputs=["text", "image"], parameters=["tools"]),
    ]
    assert [model.id for model in select_vision_models(records)] == ["vision/good"]


def test_model_properties_and_context_sorting() -> None:
    records = [
        record("small/model", context=1000),
        record("large/model", context=1000000),
    ]
    selected = select_free_models(records)
    assert selected[0].id == "large/model"
    assert selected[0].context_length == 1_000_000
    assert selected[0].supports_tools is True
    assert selected[0].supports_structured_output is True
    assert selected[0].is_free is True


def test_malformed_records_are_ignored() -> None:
    records = [
        {"id": ""},
        {"name": "no id"},
        record("ok/model"),
    ]
    assert [model.id for model in select_free_models(records)] == ["ok/model"]


def test_available_model_ids_reads_openai_compatible_gateway_records() -> None:
    records = [
        {"id": "provider/model-b"},
        {"id": "provider/model-a"},
        {"id": "provider/model-a"},
        {"name": "missing id"},
        {"id": ""},
    ]
    assert available_model_ids(records) == [
        "provider/model-a",
        "provider/model-b",
    ]
