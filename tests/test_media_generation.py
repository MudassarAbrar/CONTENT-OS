from __future__ import annotations

import base64
from io import BytesIO
import urllib.error
import urllib.request

import pytest
from PIL import Image

from contentos.media import generation
from contentos.media.generation import (
    MediaGenerationError,
    MediaRequestRejected,
    ProviderAttemptError,
    ProviderConfig,
)


def _png_bytes() -> bytes:
    output = BytesIO()
    Image.new("RGB", (20, 20), color="blue").save(output, format="PNG")
    return output.getvalue()


def test_generation_falls_back_and_saves_platform_sized_media(monkeypatch, tmp_path):
    configs = (
        ProviderConfig("pollinations", "primary-key", "image-model"),
        ProviderConfig("agnes", "fallback-key", "agnes-model"),
    )
    monkeypatch.setattr(generation, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(
        generation,
        "_provider_configs",
        lambda kind: configs,
    )

    def generate(config, *, kind, **kwargs):
        if config.name == "pollinations":
            raise ProviderAttemptError("pollinations: temporary failure")
        if kind == "image":
            return _png_bytes()
        return b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00"

    monkeypatch.setattr(generation, "_pollinations_generate", generate)
    monkeypatch.setattr(generation, "_agnes_image", lambda *args, **kwargs: _png_bytes())
    monkeypatch.setattr(
        generation,
        "_agnes_video",
        lambda *args, **kwargs: b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00",
    )

    result = generation.generate_media_bundle(
        "A bright product launch image", platform="instagram", duration_seconds=4
    )

    assert result["status"] == "complete"
    assert result["thumbnail"]["provider"] == "agnes"
    assert result["thumbnail"]["width"] == 1080
    assert result["thumbnail"]["height"] == 1350
    assert result["video"]["provider"] == "agnes"
    image_path = tmp_path / f"{result['id']}-thumbnail.jpg"
    video_path = tmp_path / f"{result['id']}-video.mp4"
    assert image_path.is_file()
    assert video_path.read_bytes()[4:8] == b"ftyp"
    with Image.open(image_path) as image:
        assert image.size == (1080, 1350)


def test_prompt_rejection_does_not_try_another_provider(monkeypatch):
    configs = (
        ProviderConfig("pollinations", "primary-key", "image-model"),
        ProviderConfig("agnes", "fallback-key", "agnes-model"),
    )
    monkeypatch.setattr(generation, "_provider_configs", lambda kind: configs)
    attempted = []

    def reject(config, timeout):
        attempted.append(config.name)
        raise MediaRequestRejected("provider rejected prompt")

    with pytest.raises(MediaRequestRejected):
        generation._generate_with_fallback("image", reject)

    assert attempted == ["pollinations"]


def test_missing_provider_credentials_is_explicit(monkeypatch):
    monkeypatch.setattr(
        generation,
        "_provider_configs",
        lambda kind: (ProviderConfig("pollinations", None, "image-model"),),
    )

    with pytest.raises(MediaGenerationError, match="No image/video provider API key"):
        generation._generate_with_fallback("image", lambda config, timeout: b"unused")


def test_legacy_generic_key_is_only_assigned_to_its_matching_provider(monkeypatch):
    for name in (
        "POLLINATIONS_API_KEY",
        "AGNES_API_KEY",
        "ZHIPU_API_KEY",
        "IMAGE_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MEDIA_PROVIDER_ORDER", "pollinations,agnes,zhipu")
    monkeypatch.setenv("IMAGE_API_KEY", "legacy-key")
    monkeypatch.setenv("IMAGE_API_BASE", "https://gen.pollinations.ai")

    configs = generation._provider_configs("image")

    assert configs[0].name == "pollinations"
    assert configs[0].api_key == "legacy-key"
    assert [config.api_key for config in configs[1:]] == [None, None]


def test_provider_budget_error_allows_fallback(monkeypatch):
    def out_of_budget(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 402, "payment required", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", out_of_budget)
    request = urllib.request.Request("https://gen.pollinations.ai/image/test")

    with pytest.raises(ProviderAttemptError, match="HTTP 402"):
        generation._request_bytes(
            request, timeout=1, max_bytes=1024, provider="pollinations"
        )


def test_pollinations_video_uses_bearer_and_requested_duration(monkeypatch):
    config = ProviderConfig("pollinations", "secret", "google/veo-3.1-fast")
    captured = {}

    def request_bytes(request, **kwargs):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["accept"] = request.get_header("Accept")
        return b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00", "video/mp4"

    monkeypatch.setattr(generation, "_request_bytes", request_bytes)
    content = generation._pollinations_generate(
        config,
        kind="video",
        prompt="A calm ocean",
        width=1200,
        height=1200,
        duration_seconds=4,
        timeout=30,
    )

    assert "model=google%2Fveo-3.1-fast" in captured["url"]
    assert "duration=4" in captured["url"]
    assert captured["authorization"] == "Bearer secret"
    assert captured["accept"] == "video/mp4"
    assert content[4:8] == b"ftyp"


def test_agnes_image_uses_documented_endpoint_and_base64_output(monkeypatch):
    config = ProviderConfig("agnes", "secret", "agnes-image-2.1-flash")
    image = _png_bytes()
    captured = {}

    def json_request(url, payload, **kwargs):
        captured["url"] = url
        captured["payload"] = payload
        captured["api_key"] = kwargs["api_key"]
        return {"data": [{"b64_json": base64.b64encode(image).decode("ascii")}]}

    monkeypatch.setattr(generation, "_json_request", json_request)
    content = generation._agnes_image(
        config, prompt="A quiet landscape", ratio="1:1", timeout=30
    )

    assert captured["url"] == "https://apihub.agnes-ai.com/v1/images/generations"
    assert captured["payload"]["model"] == "agnes-image-2.1-flash"
    assert captured["payload"]["return_base64"] is True
    assert captured["api_key"] == "secret"
    assert content == image


def test_zhipu_video_polls_async_result(monkeypatch):
    config = ProviderConfig("zhipu", "secret", "cogvideox-flash")
    calls = []

    def json_request(url, payload, **kwargs):
        calls.append(("post", url, payload))
        return {"id": "task-1"}

    def bearer_request(url, **kwargs):
        calls.append(("poll", url, kwargs["api_key"]))
        return {
            "task_status": "SUCCESS",
            "video_result": [{"url": "https://cdn.bigmodel.cn/video.mp4"}],
        }

    monkeypatch.setattr(generation, "_json_request", json_request)
    monkeypatch.setattr(generation, "_bearer_request", bearer_request)
    monkeypatch.setattr(
        generation,
        "_download_provider_url",
        lambda url, **kwargs: b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00",
    )
    monkeypatch.setattr(generation.time, "sleep", lambda duration: None)

    content = generation._zhipu_video(
        config, prompt="A quiet landscape", size="1024x1024", timeout=30
    )

    assert calls[0][1] == "https://open.bigmodel.cn/api/paas/v4/videos/generations"
    assert calls[1][1] == "https://open.bigmodel.cn/api/paas/v4/async-result/task-1"
    assert calls[1][2] == "secret"
    assert content[4:8] == b"ftyp"
