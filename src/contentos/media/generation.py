"""Server-side image and short-video generation with provider fallbacks."""

from __future__ import annotations

import base64
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable, Literal, Mapping

from dotenv import load_dotenv
from PIL import Image, ImageOps, UnidentifiedImageError

from contentos.profiles import load_profile
from contentos.settings import PROJECT_ROOT, env_int, env_str

load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

ProviderName = Literal["pollinations", "agnes", "zhipu"]
MediaKind = Literal["image", "video"]

MEDIA_DIR = PROJECT_ROOT / "data" / "generated-media"
DEFAULT_PROVIDER_ORDER = ("pollinations", "agnes", "zhipu")
MAX_PROMPT_CHARS = 2_000
MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_VIDEO_BYTES = 120 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024


class MediaGenerationError(RuntimeError):
    """Raised when a media request cannot safely produce an artifact."""


class ProviderAttemptError(RuntimeError):
    """A provider failed in a way that permits trying the next provider."""


class MediaRequestRejected(MediaGenerationError):
    """The provider rejected the prompt; do not retry it with another provider."""


@dataclass(frozen=True)
class ProviderConfig:
    name: ProviderName
    api_key: str | None
    model: str


@dataclass(frozen=True)
class GeneratedMedia:
    provider: str
    content: bytes


def _provider_order() -> tuple[ProviderName, ...]:
    raw = env_str("MEDIA_PROVIDER_ORDER")
    if raw is None:
        return DEFAULT_PROVIDER_ORDER
    names = tuple(part.strip().casefold() for part in raw.split(",") if part.strip())
    allowed = set(DEFAULT_PROVIDER_ORDER)
    if not names or len(set(names)) != len(names) or set(names) - allowed:
        raise MediaGenerationError(
            "MEDIA_PROVIDER_ORDER must list pollinations, agnes, and/or zhipu "
            "once each, in fallback order"
        )
    return names  # type: ignore[return-value]


def _legacy_provider(kind: MediaKind) -> ProviderName | None:
    base = env_str(f"{kind.upper()}_API_BASE")
    if not base:
        return None
    try:
        host = (urllib.parse.urlsplit(base).hostname or "").casefold()
    except ValueError:
        return None
    if host == "gen.pollinations.ai":
        return "pollinations"
    if host in {"apihub.agnes-ai.com", "api.agnes-ai.cn"}:
        return "agnes"
    if host == "open.bigmodel.cn":
        return "zhipu"
    return None


def _provider_configs(kind: MediaKind) -> tuple[ProviderConfig, ...]:
    configs: list[ProviderConfig] = []
    legacy_provider = _legacy_provider(kind)
    for name in _provider_order():
        if name == "pollinations":
            key = env_str("POLLINATIONS_API_KEY")
            if not key and legacy_provider == name:
                key = env_str(f"{kind.upper()}_API_KEY")
            model_name = f"POLLINATIONS_{kind.upper()}_MODEL"
            default_model = (
                "black-forest-labs/flux.1-schnell"
                if kind == "image"
                else "google/veo-3.1-fast"
            )
        elif name == "agnes":
            key = env_str("AGNES_API_KEY")
            if not key and legacy_provider == name:
                key = env_str(f"{kind.upper()}_API_KEY")
            model_name = f"AGNES_{kind.upper()}_MODEL"
            default_model = (
                "agnes-image-2.1-flash" if kind == "image" else "agnes-video-v2.0"
            )
            if legacy_provider == name and env_str(f"{kind.upper()}_MODEL"):
                model_name = "IMAGE_MODEL" if kind == "image" else "VIDEO_MODEL"
        else:
            key = env_str("ZHIPU_API_KEY")
            if not key and legacy_provider == name:
                key = env_str(f"{kind.upper()}_API_KEY")
            model_name = f"ZHIPU_{kind.upper()}_MODEL"
            default_model = "cogview-3-flash" if kind == "image" else "cogvideox-flash"

        configs.append(
            ProviderConfig(
                name=name,
                api_key=key,
                model=env_str(model_name, default_model) or default_model,
            )
        )
    return tuple(configs)


def _request_bytes(
    request: urllib.request.Request,
    *,
    timeout: float,
    max_bytes: int,
    provider: ProviderName,
) -> tuple[bytes, str]:
    try:
        with urllib.request.urlopen(request, timeout=max(timeout, 1.0)) as response:
            _content_length(response, provider=provider, max_bytes=max_bytes)
            payload = response.read(max_bytes + 1)
            if len(payload) > max_bytes:
                raise ProviderAttemptError(f"{provider}: response exceeds size limit")
            return payload, response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        if 400 <= exc.code < 500 and exc.code not in {401, 402, 404, 408, 429}:
            raise MediaRequestRejected(
                f"{provider} rejected the request (HTTP {exc.code}); "
                "review the prompt and try again"
            ) from exc
        raise ProviderAttemptError(f"{provider}: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
        raise ProviderAttemptError(f"{provider}: connection or timeout error") from exc


def _request_json(
    request: urllib.request.Request,
    *,
    timeout: float,
    provider: ProviderName,
) -> dict[str, object]:
    body, _ = _request_bytes(
        request,
        timeout=timeout,
        max_bytes=MAX_JSON_BYTES,
        provider=provider,
    )
    try:
        result = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProviderAttemptError(f"{provider}: invalid JSON response") from exc
    if not isinstance(result, dict):
        raise ProviderAttemptError(f"{provider}: response was not a JSON object")
    return result


def _content_length(response, *, provider: ProviderName, max_bytes: int) -> None:
    value = response.headers.get("Content-Length")
    if not value:
        return
    try:
        content_length = int(value)
    except ValueError as exc:
        raise ProviderAttemptError(f"{provider}: invalid response size") from exc
    if content_length < 0 or content_length > max_bytes:
        raise ProviderAttemptError(f"{provider}: response exceeds size limit")


def _json_request(
    url: str,
    payload: Mapping[str, object],
    *,
    api_key: str,
    timeout: float,
    provider: ProviderName,
) -> dict[str, object]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    return _request_json(request, timeout=timeout, provider=provider)


def _validate_provider_url(url: str, allowed_domains: tuple[str, ...]) -> None:
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").casefold()
    try:
        port = parsed.port
    except ValueError as exc:
        raise ProviderAttemptError("provider returned a disallowed media URL") from exc
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username
        or parsed.password
        or (port is not None and port != 443)
        or not any(
            host == domain or host.endswith(f".{domain}")
            for domain in allowed_domains
        )
    ):
        raise ProviderAttemptError("provider returned a disallowed media URL")


class _ProviderRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_domains: tuple[str, ...]) -> None:
        super().__init__()
        self.allowed_domains = allowed_domains

    def redirect_request(self, request, fp, code, message, headers, new_url):
        _validate_provider_url(new_url, self.allowed_domains)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def _download_provider_url(
    url: str,
    *,
    provider: ProviderName,
    timeout: float,
    max_bytes: int,
) -> bytes:
    domains = {
        "agnes": ("agnes-ai.cn", "agnes-ai.space"),
        "zhipu": ("bigmodel.cn",),
        "pollinations": ("pollinations.ai",),
    }[provider]
    _validate_provider_url(url, domains)
    request = urllib.request.Request(url, headers={"Accept": "*/*"})
    opener = urllib.request.build_opener(_ProviderRedirectHandler(domains))
    try:
        with opener.open(request, timeout=max(timeout, 1.0)) as response:
            _validate_provider_url(response.geturl(), domains)
            _content_length(response, provider=provider, max_bytes=max_bytes)
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise ProviderAttemptError(f"{provider}: media exceeds size limit")
            return body
    except urllib.error.HTTPError as exc:
        raise ProviderAttemptError(f"{provider}: media download HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
        raise ProviderAttemptError(f"{provider}: media download failed") from exc


def _media_from_response(
    result: Mapping[str, object],
    *,
    provider: ProviderName,
    kind: MediaKind,
    timeout: float,
) -> bytes:
    data = result.get("data")
    if isinstance(data, list) and data and isinstance(data[0], Mapping):
        item = data[0]
        encoded = item.get("b64_json")
        if isinstance(encoded, str):
            try:
                return base64.b64decode(encoded, validate=True)
            except ValueError as exc:
                raise ProviderAttemptError(f"{provider}: invalid base64 media") from exc
        url = item.get("url")
        if isinstance(url, str):
            return _download_provider_url(
                url,
                provider=provider,
                timeout=timeout,
                max_bytes=MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES,
            )
    raise ProviderAttemptError(f"{provider}: response did not contain generated media")


def _bearer_request(
    url: str,
    *,
    api_key: str,
    provider: ProviderName,
    timeout: float,
) -> dict[str, object]:
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    )
    return _request_json(request, timeout=timeout, provider=provider)


def _pollinations_generate(
    config: ProviderConfig,
    *,
    kind: MediaKind,
    prompt: str,
    width: int,
    height: int,
    duration_seconds: int,
    timeout: float,
) -> bytes:
    assert config.api_key
    route = "image" if kind == "image" else "video"
    url = f"https://gen.pollinations.ai/{route}/{urllib.parse.quote(prompt, safe='')}"
    params: dict[str, str] = {"model": config.model}
    if kind == "image":
        params.update({"width": str(width), "height": str(height)})
    else:
        params["duration"] = str(duration_seconds)
    url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Accept": "image/*" if kind == "image" else "video/mp4",
        },
    )
    payload, _ = _request_bytes(
        request,
        timeout=timeout,
        max_bytes=MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES,
        provider=config.name,
    )
    return payload


def _agnes_image(
    config: ProviderConfig, *, prompt: str, ratio: str, timeout: float
) -> bytes:
    assert config.api_key
    result = _json_request(
        "https://apihub.agnes-ai.com/v1/images/generations",
        {
            "model": config.model,
            "prompt": prompt,
            "size": "1K",
            "ratio": ratio,
            "return_base64": True,
        },
        api_key=config.api_key,
        timeout=timeout,
        provider=config.name,
    )
    return _media_from_response(
        result, provider=config.name, kind="image", timeout=timeout
    )


def _agnes_video(
    config: ProviderConfig,
    *,
    prompt: str,
    width: int,
    height: int,
    duration_seconds: int,
    timeout: float,
) -> bytes:
    assert config.api_key
    frame_rate = 24
    frames = max(9, 8 * round((duration_seconds * frame_rate - 1) / 8) + 1)
    result = _json_request(
        "https://api.agnes-ai.cn/v1/videos",
        {
            "model": config.model,
            "prompt": prompt,
            "width": width,
            "height": height,
            "num_frames": frames,
            "frame_rate": frame_rate,
        },
        api_key=config.api_key,
        timeout=timeout,
        provider=config.name,
    )
    video_id = result.get("video_id") or result.get("task_id") or result.get("id")
    if not isinstance(video_id, str) or not video_id:
        raise ProviderAttemptError("agnes: video task response had no task ID")

    deadline = time.monotonic() + timeout
    while True:
        metadata = result.get("metadata")
        media_url = metadata.get("url") if isinstance(metadata, Mapping) else None
        status = str(result.get("status") or "").casefold()
        if status == "completed" and isinstance(media_url, str):
            return _download_provider_url(
                media_url,
                provider="agnes",
                timeout=max(1.0, deadline - time.monotonic()),
                max_bytes=MAX_VIDEO_BYTES,
            )
        if status == "failed":
            raise ProviderAttemptError("agnes: video task failed")

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProviderAttemptError("agnes: video generation timed out")
        time.sleep(min(2.0, remaining))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProviderAttemptError("agnes: video generation timed out")
        query = urllib.parse.urlencode({"video_id": video_id})
        result = _bearer_request(
            f"https://api.agnes-ai.cn/agnesapi?{query}",
            api_key=config.api_key,
            provider="agnes",
            timeout=remaining,
        )


def _zhipu_image(
    config: ProviderConfig,
    *,
    prompt: str,
    size: str,
    timeout: float,
) -> bytes:
    assert config.api_key
    result = _json_request(
        "https://open.bigmodel.cn/api/paas/v4/images/generations",
        {"model": config.model, "prompt": prompt, "size": size},
        api_key=config.api_key,
        timeout=timeout,
        provider=config.name,
    )
    return _media_from_response(
        result, provider=config.name, kind="image", timeout=timeout
    )


def _zhipu_video(
    config: ProviderConfig,
    *,
    prompt: str,
    size: str,
    timeout: float,
) -> bytes:
    assert config.api_key
    result = _json_request(
        "https://open.bigmodel.cn/api/paas/v4/videos/generations",
        {"model": config.model, "prompt": prompt, "size": size},
        api_key=config.api_key,
        timeout=timeout,
        provider=config.name,
    )
    task_id = result.get("id") or result.get("task_id")
    if not isinstance(task_id, str) or not task_id:
        raise ProviderAttemptError("zhipu: video task response had no task ID")

    deadline = time.monotonic() + timeout
    while True:
        status = str(result.get("task_status") or "").upper()
        videos = result.get("video_result")
        if status == "SUCCESS" and isinstance(videos, list) and videos:
            first = videos[0]
            media_url = first.get("url") if isinstance(first, Mapping) else None
            if isinstance(media_url, str):
                return _download_provider_url(
                    media_url,
                    provider="zhipu",
                    timeout=max(1.0, deadline - time.monotonic()),
                    max_bytes=MAX_VIDEO_BYTES,
                )
            raise ProviderAttemptError("zhipu: completed video task had no media URL")
        if status == "FAIL":
            raise ProviderAttemptError("zhipu: video task failed")

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProviderAttemptError("zhipu: video generation timed out")
        time.sleep(min(2.0, remaining))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProviderAttemptError("zhipu: video generation timed out")
        result = _bearer_request(
            "https://open.bigmodel.cn/api/paas/v4/async-result/"
            + urllib.parse.quote(task_id, safe=""),
            api_key=config.api_key,
            provider="zhipu",
            timeout=remaining,
        )


def _format_ratio(width: int, height: int) -> str:
    ratio = width / height
    if 0.9 <= ratio <= 1.1:
        return "1:1"
    if ratio < 0.9:
        return "3:4" if ratio >= 0.6 else "9:16"
    return "4:3" if ratio <= 1.45 else "16:9"


def _normalize_image(content: bytes, *, platform: str) -> tuple[bytes, int, int]:
    profile = load_profile(platform)  # type: ignore[arg-type]
    width, height = profile.image_width, profile.image_height
    try:
        with Image.open(BytesIO(content)) as source:
            if source.width * source.height > 40_000_000:
                raise ProviderAttemptError("provider image dimensions exceed safe limit")
            source.load()
            image = ImageOps.fit(
                source.convert("RGB"),
                (width, height),
                method=getattr(Image, "Resampling", Image).LANCZOS,
            )
            output = BytesIO()
            image.save(output, format="JPEG", quality=90, optimize=True)
    except (
        OSError,
        UnidentifiedImageError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise ProviderAttemptError("provider returned an invalid image") from exc
    return output.getvalue(), width, height


def _validate_video(content: bytes) -> bytes:
    if len(content) < 12 or content[4:8] != b"ftyp":
        raise ProviderAttemptError("provider returned an invalid MP4 video")
    return content


def _generate_with_fallback(
    kind: MediaKind,
    create: Callable[[ProviderConfig, float], bytes],
) -> GeneratedMedia:
    timeout_name = (
        "MEDIA_IMAGE_TIMEOUT_SECONDS" if kind == "image" else "MEDIA_VIDEO_TIMEOUT_SECONDS"
    )
    default_timeout = 90 if kind == "image" else 240
    try:
        total_timeout = env_int(timeout_name, default_timeout)
    except ValueError as exc:
        raise MediaGenerationError(str(exc)) from exc
    if total_timeout < 1:
        raise MediaGenerationError(f"{timeout_name} must be at least 1")
    deadline = time.monotonic() + total_timeout
    failures: list[str] = []
    configured_key = False

    for config in _provider_configs(kind):
        if not config.api_key:
            failures.append(f"{config.name}: API key not configured")
            continue
        configured_key = True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            failures.append("generation time budget exhausted")
            break
        try:
            content = create(config, remaining)
            return GeneratedMedia(provider=config.name, content=content)
        except MediaRequestRejected:
            raise
        except ProviderAttemptError as exc:
            failures.append(str(exc))

    if not configured_key:
        raise MediaGenerationError(
            "No image/video provider API key is configured. Set POLLINATIONS_API_KEY, "
            "AGNES_API_KEY, or ZHIPU_API_KEY in .env."
        )
    raise MediaGenerationError(
        f"{kind.capitalize()} generation failed: " + "; ".join(failures)
    )


def generate_media_bundle(
    prompt: str,
    *,
    platform: str,
    duration_seconds: int = 4,
) -> dict[str, object]:
    """Generate a platform-sized thumbnail and a short MP4 on user request."""
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        raise MediaGenerationError("prompt is required")
    if len(clean_prompt) > MAX_PROMPT_CHARS:
        raise MediaGenerationError(
            f"prompt must be at most {MAX_PROMPT_CHARS} characters"
        )
    if any(
        not character.isprintable() and character not in "\n\r\t"
        for character in clean_prompt
    ):
        raise MediaGenerationError("prompt contains unsupported control characters")
    if platform not in {"linkedin", "instagram"}:
        raise MediaGenerationError("platform must be linkedin or instagram")
    if not 3 <= duration_seconds <= 10:
        raise MediaGenerationError("duration_seconds must be between 3 and 10")

    profile = load_profile(platform)  # type: ignore[arg-type]
    width, height = profile.image_width, profile.image_height
    ratio = _format_ratio(width, height)
    media_id = uuid.uuid4().hex
    try:
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MediaGenerationError("could not create generated media storage") from exc

    errors: dict[str, str] = {}
    result: dict[str, object] = {
        "id": media_id,
        "status": "complete",
        "thumbnail": None,
        "video": None,
        "errors": errors,
    }

    thumbnail_prompt = (
        f"Create a polished social-media thumbnail for {platform}. "
        "Use an original, professional visual, strong composition, and no readable "
        f"text, logos, or watermarks. Topic and creative direction: {clean_prompt}"
    )

    def create_thumbnail(config: ProviderConfig, timeout: float) -> bytes:
        if config.name == "pollinations":
            raw = _pollinations_generate(
                config,
                kind="image",
                prompt=thumbnail_prompt,
                width=width,
                height=height,
                duration_seconds=duration_seconds,
                timeout=timeout,
            )
        elif config.name == "agnes":
            raw = _agnes_image(
                config, prompt=thumbnail_prompt, ratio=ratio, timeout=timeout
            )
        else:
            zhipu_size = "1024x1024" if ratio == "1:1" else "864x1152"
            raw = _zhipu_image(
                config, prompt=thumbnail_prompt, size=zhipu_size, timeout=timeout
            )
        return _normalize_image(raw, platform=platform)[0]

    try:
        thumbnail = _generate_with_fallback("image", create_thumbnail)
        thumbnail_path = MEDIA_DIR / f"{media_id}-thumbnail.jpg"
        try:
            thumbnail_path.write_bytes(thumbnail.content)
        except OSError as exc:
            raise MediaGenerationError("could not save generated thumbnail") from exc
        result["thumbnail"] = {
            "provider": thumbnail.provider,
            "width": width,
            "height": height,
        }
    except MediaGenerationError as exc:
        errors["thumbnail"] = str(exc)

    video_prompt = (
        f"Create a short {duration_seconds}-second social-media video for {platform}. "
        "Use natural motion, a clear subject, polished lighting, and no text, logos, "
        f"or watermarks. Creative direction: {clean_prompt}"
    )

    def create_video(config: ProviderConfig, timeout: float) -> bytes:
        if config.name == "pollinations":
            raw = _pollinations_generate(
                config,
                kind="video",
                prompt=video_prompt,
                width=width,
                height=height,
                duration_seconds=duration_seconds,
                timeout=timeout,
            )
        elif config.name == "agnes":
            if ratio == "1:1":
                video_width, video_height = 768, 768
            elif ratio in {"3:4", "9:16"}:
                video_width, video_height = 576, 768
            else:
                video_width, video_height = 768, 432
            raw = _agnes_video(
                config,
                prompt=video_prompt,
                width=video_width,
                height=video_height,
                duration_seconds=duration_seconds,
                timeout=timeout,
            )
        else:
            zhipu_size = "1024x1024" if ratio == "1:1" else "960x1280"
            raw = _zhipu_video(
                config,
                prompt=video_prompt,
                size=zhipu_size,
                timeout=timeout,
            )
        return _validate_video(raw)

    try:
        video = _generate_with_fallback("video", create_video)
        video_path = MEDIA_DIR / f"{media_id}-video.mp4"
        try:
            video_path.write_bytes(video.content)
        except OSError as exc:
            raise MediaGenerationError("could not save generated video") from exc
        result["video"] = {
            "provider": video.provider,
            "duration_seconds": duration_seconds,
        }
    except MediaGenerationError as exc:
        errors["video"] = str(exc)

    if result["thumbnail"] is None and result["video"] is None:
        details = "; ".join(
            f"{name}: {message}" for name, message in errors.items()
        )
        raise MediaGenerationError(details or "image and video generation failed")
    if result["thumbnail"] is None or result["video"] is None:
        result["status"] = "partial"
    return result


def media_file_path(media_id: str, kind: str) -> Path | None:
    """Resolve a generated file using an opaque ID and a fixed media suffix."""
    if not re.fullmatch(r"[0-9a-f]{32}", media_id):
        return None
    suffix = {"thumbnail": "thumbnail.jpg", "video": "video.mp4"}.get(kind)
    if suffix is None:
        return None
    path = MEDIA_DIR / f"{media_id}-{suffix}"
    return path if path.is_file() else None

