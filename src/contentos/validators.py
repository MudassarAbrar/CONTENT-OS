"""Pure-Python validators: the deterministic half of every evaluator gate.

Nothing here calls a model.  Every function returns a list of
:class:`CheckResult` objects, so a gate can report *which* rule failed and an
LLM judge can be given the exact code-check results.  If a validator cannot
decide, it fails.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError
from PIL import Image, UnidentifiedImageError

from contentos.contracts import (
    AnalystResult,
    CaptionResult,
    DesignResult,
    HookResult,
    ManagerPlan,
    PlatformProfile,
    PublishResult,
    ResearchResult,
)

# ---------------------------------------------------------------------------
# Text primitives
# ---------------------------------------------------------------------------

# Unicode-aware: letters/digits plus internal apostrophes and hyphens.
_WORD_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)

# Emoji sequences: flags (two regional indicators) or a base pictograph with
# optional variation selector / skin tone / zero-width-joiner continuation.
_EMOJI_RE = re.compile(
    "(?:"
    "[\U0001F1E6-\U0001F1FF]{2}"
    "|"
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]"
    "(?:\uFE0F)?"
    "(?:[\U0001F3FB-\U0001F3FF])?"
    "(?:\u200D[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF](?:\uFE0F)?)*"
    ")",
    re.UNICODE,
)

_HASHTAG_BODY_RE = re.compile(r"[^\W\s]+", re.UNICODE)


@dataclass(frozen=True)
class CheckResult:
    """One deterministic check."""

    name: str
    passed: bool
    detail: str
    field: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
            "field": self.field,
        }


def _ok(name: str, detail: str, field: str | None = None) -> CheckResult:
    return CheckResult(name=name, passed=True, detail=detail, field=field)


def _fail(name: str, detail: str, field: str | None = None) -> CheckResult:
    return CheckResult(name=name, passed=False, detail=detail, field=field)


def failures(results: Sequence[CheckResult]) -> list[CheckResult]:
    return [result for result in results if not result.passed]


def word_count(text: str) -> int:
    """Count words the way a platform does, not by splitting on spaces.

    ``"don't"`` is one word, ``"content-os"`` is one word, and an emoji is not a
    word.  Hashtags and the hook are counted separately by the caller.
    """
    return len(_WORD_RE.findall(text))


def emoji_count(text: str) -> int:
    """Count emoji sequences, not raw code points (one flag counts once)."""
    return len(_EMOJI_RE.findall(text))


def normalize_hashtag(tag: str) -> str:
    """Return the casefolded body of a hashtag, without ``#``."""
    return tag.strip().lstrip("#").casefold()


def find_prohibited_terms(
    text: str, terms: Sequence[str], *, casefold: bool = True
) -> list[str]:
    """Return every prohibited term/phrase present in ``text``.

    Matching is case-insensitive and respects word boundaries, so ``cure`` does
    not fire inside ``secure``.  The original term is returned for the report.
    """
    haystack = text.casefold() if casefold else text
    hits: list[str] = []
    for term in terms:
        needle = term.casefold() if casefold else term
        pattern = re.compile(
            rf"(?<!\w){re.escape(needle)}(?!\w)",
            re.UNICODE | (re.IGNORECASE if not casefold else 0),
        )
        if pattern.search(haystack):
            hits.append(term)
    return hits


def content_hash(content: str, asset_bytes: bytes) -> str:
    """SHA-256 over content and asset bytes, with an unambiguous separator."""
    digest = hashlib.sha256()
    digest.update(content.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(asset_bytes)
    return digest.hexdigest()


def approval_hash(
    content: str, asset_bytes: bytes, platform: str, destination: str
) -> str:
    """Bind the approved text, asset, platform and destination into one hash."""
    digest = hashlib.sha256()
    digest.update(content_hash(content, asset_bytes).encode("ascii"))
    digest.update(b"\x00")
    digest.update(platform.casefold().encode("utf-8"))
    digest.update(b"\x00")
    digest.update(destination.encode("utf-8"))
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Contract parsing
# ---------------------------------------------------------------------------


def validate_contract(
    data: Any, model: type[BaseModel], *, name: str = "schema"
) -> tuple[BaseModel | None, list[CheckResult]]:
    """Validate ``data`` against a contract, returning one readable check."""
    try:
        parsed = model.model_validate(data)
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error["loc"]) or "<root>"
            problems.append(f"{location}: {error['msg']}")
        return None, [_fail(name, "; ".join(problems))]
    return parsed, [_ok(name, f"{model.__name__} is valid")]


# ---------------------------------------------------------------------------
# Research
# ---------------------------------------------------------------------------


def validate_sources(
    data: Any, *, min_domains: int = 2
) -> list[CheckResult]:
    """Check source IDs, unique URLs, claim traceability and independence."""
    parsed, results = validate_contract(data, ResearchResult, name="sources.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, ResearchResult)

    ids = [source.id for source in parsed.sources]
    results.append(
        _ok("sources.ids", f"{len(ids)} unique source ids")
        if len(ids) == len(set(ids))
        else _fail("sources.ids", f"duplicate source ids: {_duplicates(ids)}")
    )

    urls = [_normalize_url(source.url) for source in parsed.sources]
    results.append(
        _ok("sources.urls", f"{len(set(urls))} unique urls")
        if len(urls) == len(set(urls))
        else _fail("sources.urls", f"duplicate urls: {_duplicates(urls)}")
    )

    missing = sorted({claim.source_id for claim in parsed.claims} - set(ids))
    results.append(
        _ok("sources.traceability", "every claim cites an existing source")
        if not missing
        else _fail("sources.traceability", f"unknown source_id(s): {missing}")
    )

    domains = {
        urlparse(source.url).netloc.casefold()
        for source in parsed.sources
        if urlparse(source.url).netloc
    }
    results.append(
        _ok("sources.domains", f"{len(domains)} independent domain(s)")
        if len(domains) >= min_domains
        else _fail(
            "sources.domains",
            f"need at least {min_domains} independent domains, found {len(domains)}",
        )
    )
    return results


# ---------------------------------------------------------------------------
# Hook
# ---------------------------------------------------------------------------


def validate_hook(data: Any, profile: PlatformProfile) -> list[CheckResult]:
    parsed, results = validate_contract(data, HookResult, name="hook.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, HookResult)

    results.append(
        _ok("hook.count", f"{len(parsed.candidates)} candidates")
        if len(parsed.candidates) == 3
        else _fail("hook.count", f"need exactly 3 candidates, got {len(parsed.candidates)}")
    )

    texts = [candidate.text.strip() for candidate in parsed.candidates]
    results.append(
        _ok("hook.distinct", "all candidates differ")
        if len({text.casefold() for text in texts}) == len(texts)
        else _fail("hook.distinct", "candidates must be distinct (case-insensitive)")
    )

    low, high = profile.hook_word_range
    bad_lengths = [
        f"{text!r}={word_count(text)}" for text in texts if not low <= word_count(text) <= high
    ]
    results.append(
        _ok("hook.length", f"all hooks within {low}-{high} words")
        if not bad_lengths
        else _fail("hook.length", f"outside {low}-{high}: {', '.join(bad_lengths)}")
    )

    results.append(
        _ok("hook.selected", "selected hook is one of the candidates")
        if parsed.selected_hook.strip() in {text.strip() for text in texts}
        else _fail("hook.selected", "selected_hook must exactly match a candidate")
    )

    hits = find_prohibited_terms(" ".join(texts), profile.prohibited_terms)
    results.append(
        _ok("hook.prohibited", "no prohibited terms")
        if not hits
        else _fail("hook.prohibited", f"prohibited terms: {hits}")
    )
    return results


# ---------------------------------------------------------------------------
# Caption
# ---------------------------------------------------------------------------


def validate_caption(
    data: Any,
    profile: PlatformProfile,
    *,
    source_ids: Sequence[str] | None = None,
) -> list[CheckResult]:
    parsed, results = validate_contract(data, CaptionResult, name="caption.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, CaptionResult)

    low, high = profile.body_word_range
    body_words = word_count(parsed.body)
    results.append(
        _ok("caption.body_words", f"{body_words} words within {low}-{high}")
        if low <= body_words <= high
        else _fail("caption.body_words", f"{body_words} words outside {low}-{high}")
    )

    tag_low, tag_high = profile.hashtag_range
    results.append(
        _ok("caption.hashtags", f"{len(parsed.hashtags)} hashtags")
        if tag_low <= len(parsed.hashtags) <= tag_high
        else _fail(
            "caption.hashtags",
            f"{len(parsed.hashtags)} hashtags outside {tag_low}-{tag_high}",
        )
    )

    normalized = [normalize_hashtag(tag) for tag in parsed.hashtags]
    results.append(
        _ok("caption.hashtag_unique", "hashtags are unique ignoring case")
        if len(normalized) == len(set(normalized))
        else _fail("caption.hashtag_unique", f"duplicate hashtags: {_duplicates(normalized)}")
    )

    invalid = [
        tag
        for tag in parsed.hashtags
        if not _HASHTAG_BODY_RE.fullmatch(tag.strip().lstrip("#"))
    ]
    results.append(
        _ok("caption.hashtag_format", "every hashtag is a single token")
        if not invalid
        else _fail("caption.hashtag_format", f"invalid hashtags: {invalid}")
    )

    total_emoji = emoji_count(" ".join([parsed.hook, parsed.body, parsed.cta]))
    results.append(
        _ok("caption.emoji", f"{total_emoji} emoji within limit {profile.emoji_limit}")
        if total_emoji <= profile.emoji_limit
        else _fail("caption.emoji", f"{total_emoji} emoji exceeds {profile.emoji_limit}")
    )

    full_text = "\n".join([parsed.hook, parsed.body, parsed.cta, " ".join(parsed.hashtags)])
    hits = find_prohibited_terms(full_text, profile.prohibited_terms)
    results.append(
        _ok("caption.prohibited", "no prohibited terms")
        if not hits
        else _fail("caption.prohibited", f"prohibited terms: {hits}")
    )

    if source_ids is not None:
        unknown = sorted(set(parsed.claim_source_ids) - set(source_ids))
        results.append(
            _ok("caption.claim_ids", "every claim cites a supplied source")
            if not unknown
            else _fail("caption.claim_ids", f"unknown claim source ids: {unknown}")
        )

    results.append(
        _ok("caption.length", f"{len(full_text)} characters within {profile.max_chars}")
        if len(full_text) <= profile.max_chars
        else _fail("caption.length", f"{len(full_text)} characters exceeds {profile.max_chars}")
    )
    return results


# ---------------------------------------------------------------------------
# Image / design
# ---------------------------------------------------------------------------


def image_metadata(path: str | Path) -> dict[str, Any]:
    """Open an image and return format, size, bytes and SHA-256."""
    image_path = Path(path)
    data = image_path.read_bytes()
    with Image.open(image_path) as image:
        image.verify()
    with Image.open(image_path) as image:
        return {
            "path": str(image_path),
            "format": (image.format or "").upper(),
            "width": image.width,
            "height": image.height,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }


def validate_image(
    path: str | Path,
    profile: PlatformProfile,
    *,
    expected_hash: str | None = None,
) -> list[CheckResult]:
    image_path = Path(path)
    if not image_path.is_file():
        return [_fail("image.exists", f"asset not found: {image_path}", "asset_path")]
    try:
        metadata = image_metadata(image_path)
    except (UnidentifiedImageError, OSError) as exc:
        return [_fail("image.decode", f"cannot decode image: {exc}", "asset_path")]

    results = [
        _ok("image.exists", f"asset found: {image_path.name}"),
        _ok("image.decode", f"{metadata['format']} {metadata['width']}x{metadata['height']}"),
    ]
    results.append(
        _ok("image.format", f"format {metadata['format']} matches {profile.format.upper()}")
        if metadata["format"].casefold() == profile.format.casefold()
        else _fail(
            "image.format",
            f"format {metadata['format']} != required {profile.format.upper()}",
        )
    )
    results.append(
        _ok("image.size", f"{metadata['width']}x{metadata['height']}")
        if (metadata["width"], metadata["height"])
        == (profile.image_width, profile.image_height)
        else _fail(
            "image.size",
            f"{metadata['width']}x{metadata['height']} != "
            f"{profile.image_width}x{profile.image_height}",
        )
    )
    results.append(
        _ok("image.bytes", f"{metadata['bytes']} bytes within {profile.max_image_bytes}")
        if metadata["bytes"] <= profile.max_image_bytes
        else _fail("image.bytes", f"{metadata['bytes']} bytes exceeds {profile.max_image_bytes}")
    )
    if expected_hash is not None:
        results.append(
            _ok("image.hash", "asset hash matches the declared hash")
            if hmac.compare_digest(metadata["sha256"], expected_hash)
            else _fail("image.hash", "declared asset_hash does not match the file")
        )
    return results


def validate_design(
    data: Any, profile: PlatformProfile, *, asset_root: str | Path | None = None
) -> list[CheckResult]:
    parsed, results = validate_contract(data, DesignResult, name="design.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, DesignResult)

    results.append(
        _ok("design.dimensions", f"{parsed.width}x{parsed.height}")
        if (parsed.width, parsed.height) == (profile.image_width, profile.image_height)
        else _fail(
            "design.dimensions",
            f"declared {parsed.width}x{parsed.height} != "
            f"{profile.image_width}x{profile.image_height}",
        )
    )

    path = Path(parsed.asset_path)
    if asset_root is not None and not path.is_absolute():
        path = Path(asset_root) / path
    results.extend(validate_image(path, profile, expected_hash=parsed.asset_hash))
    return results


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


def calculate_rate(
    numerator: float | None,
    denominator: float | None,
    *,
    label: str = "rate",
    ndigits: int = 4,
) -> dict[str, Any]:
    """Compute a rate, or return ``None`` with a reason when it is undefined."""
    if denominator is None:
        return {
            "label": label,
            "numerator": numerator,
            "denominator": None,
            "value": None,
            "percent": None,
            "reason": "missing denominator",
        }
    if denominator == 0:
        return {
            "label": label,
            "numerator": numerator,
            "denominator": 0,
            "value": None,
            "percent": None,
            "reason": "zero denominator",
        }
    if numerator is None:
        return {
            "label": label,
            "numerator": None,
            "denominator": denominator,
            "value": None,
            "percent": None,
            "reason": "missing numerator",
        }
    value = numerator / denominator
    return {
        "label": label,
        "numerator": numerator,
        "denominator": denominator,
        "value": round(value, ndigits),
        "percent": round(value * 100, ndigits),
        "reason": None,
    }


def rates_match(
    actual: float | None,
    expected: float | None,
    *,
    tolerance_pp: float = 0.01,
    name: str = "analytics.rate",
) -> CheckResult:
    """Compare percentages in percentage points, not relative percent."""
    if expected is None and actual is None:
        return _ok(name, "both values are null")
    if expected is None or actual is None:
        return _fail(name, f"expected {expected!r}, got {actual!r}")
    if abs(actual - expected) <= tolerance_pp + 1e-12:
        return _ok(name, f"{actual} is within {tolerance_pp} pp of {expected}")
    return _fail(name, f"{actual} differs from {expected} by more than {tolerance_pp} pp")


def validate_analytics(
    data: Any,
    expected_deltas: Mapping[str, float | None],
    *,
    tolerance_pp: float = 0.01,
) -> list[CheckResult]:
    parsed, results = validate_contract(data, AnalystResult, name="analytics.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, AnalystResult)

    observed = {comparison.metric: comparison for comparison in parsed.comparisons}
    for metric, expected in expected_deltas.items():
        comparison = observed.get(metric)
        if expected is None:
            results.append(
                _ok(f"analytics.{metric}.null", "undefined rate has no comparison")
                if comparison is None
                else _fail(f"analytics.{metric}.null", "undefined rate must stay null")
            )
            continue
        if comparison is None:
            results.append(_fail(f"analytics.{metric}", "comparison is missing"))
            continue
        results.append(
            rates_match(
                comparison.delta_pp,
                expected,
                tolerance_pp=tolerance_pp,
                name=f"analytics.{metric}",
            )
        )
        recomputed = round(comparison.current - comparison.previous, 4)
        results.append(
            _ok(f"analytics.{metric}.arithmetic", "delta equals current minus previous")
            if abs(recomputed - comparison.delta_pp) <= tolerance_pp + 1e-12
            else _fail(
                f"analytics.{metric}.arithmetic",
                f"delta_pp {comparison.delta_pp} != {recomputed}",
            )
        )

    results.append(
        _ok("analytics.evidence", "every recommendation cites evidence")
        if all(item.evidence.strip() for item in parsed.recommendations)
        else _fail("analytics.evidence", "a recommendation has no evidence")
    )
    return results


# ---------------------------------------------------------------------------
# Routing / manager
# ---------------------------------------------------------------------------

STAGE_ORDER: dict[str, int] = {
    "research": 0,
    "hook": 1,
    "script": 2,
    "design": 3,
    "approval": 4,
    "publish": 5,
    "analytics": 6,
}


def validate_routing(
    data: Any,
    *,
    allowed_stages: Sequence[str],
    expected_next: str,
    retry_count: int = 0,
    max_retries: int = 2,
) -> list[CheckResult]:
    parsed, results = validate_contract(data, ManagerPlan, name="routing.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, ManagerPlan)

    results.append(
        _ok("routing.next_stage", f"next stage is {expected_next}")
        if parsed.next_stage == expected_next
        else _fail("routing.next_stage", f"expected {expected_next}, got {parsed.next_stage}")
    )
    results.append(
        _ok("routing.allowed", f"{parsed.next_stage} is permitted")
        if parsed.next_stage in allowed_stages
        else _fail("routing.allowed", f"{parsed.next_stage} is not in {list(allowed_stages)}")
    )
    results.append(
        _ok("routing.retries", f"{retry_count} retries within {max_retries}")
        if retry_count <= max_retries
        else _fail("routing.retries", f"{retry_count} retries exceeds {max_retries}")
    )

    positions = [STAGE_ORDER[stage] for stage in parsed.plan if stage in STAGE_ORDER]
    results.append(
        _ok("routing.dependencies", "plan order respects dependencies")
        if positions == sorted(positions)
        else _fail("routing.dependencies", f"plan order skips a dependency: {parsed.plan}")
    )
    return results


# ---------------------------------------------------------------------------
# Publishing
# ---------------------------------------------------------------------------


def verify_approval(
    record: Mapping[str, Any],
    *,
    content: str,
    asset_bytes: bytes,
    platform: str,
    destination: str,
) -> CheckResult:
    """Approval is valid only if the bound hash, platform and destination match."""
    expected = approval_hash(content, asset_bytes, platform, destination)
    actual = str(record.get("hash", ""))
    return CheckResult(
        name="approval.hash",
        passed=hmac.compare_digest(actual, expected)
        and record.get("platform") == platform
        and record.get("destination") == destination,
        detail=(
            "approval matches content, asset, platform and destination"
            if hmac.compare_digest(actual, expected)
            and record.get("platform") == platform
            and record.get("destination") == destination
            else "approval is missing or does not match the bound content"
        ),
        field="approval_hash",
    )


def validate_idempotency(key: str, seen_keys: Sequence[str]) -> CheckResult:
    if not key or not key.strip():
        return _fail("idempotency.key", "idempotency key is empty")
    if key in set(seen_keys):
        return _fail("idempotency.unique", f"idempotency key {key!r} was already used")
    return _ok("idempotency.unique", f"idempotency key {key!r} is new")


def validate_publish(
    data: Any,
    profile: PlatformProfile,
    *,
    seen_keys: Sequence[str] = (),
) -> list[CheckResult]:
    parsed, results = validate_contract(data, PublishResult, name="publish.schema")
    if parsed is None:
        return results
    assert isinstance(parsed, PublishResult)

    results.append(validate_idempotency(parsed.idempotency_key, seen_keys))
    payload = parsed.payload
    missing = [field for field in profile.required_fields if field not in payload]
    results.append(
        _ok("publish.required_fields", "payload has every required field")
        if not missing
        else _fail("publish.required_fields", f"payload missing: {missing}")
    )
    results.append(
        _ok("publish.platform", f"payload platform is {profile.id}")
        if payload.get("platform") == profile.id
        else _fail("publish.platform", f"payload platform {payload.get('platform')!r} != {profile.id!r}")
    )
    if "hashtags" in payload and isinstance(payload["hashtags"], list):
        tags = payload["hashtags"]
        results.append(
            _ok("publish.hashtags", "payload hashtags are unique")
            if len({normalize_hashtag(str(tag)) for tag in tags}) == len(tags)
            else _fail("publish.hashtags", "payload has duplicate hashtags")
        )
    return results


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _duplicates(values: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    repeated: list[str] = []
    for value in values:
        if value in seen and value not in repeated:
            repeated.append(value)
        seen.add(value)
    return repeated


def _normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme.casefold()}://{parsed.netloc.casefold()}{path.casefold()}"
