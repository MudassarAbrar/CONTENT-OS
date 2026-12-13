"""Content tools: deterministic validators, a judge, and a Pillow renderer.

These tools wrap the same functions the evaluation gate uses.  A model cannot
"validate" by assertion: it has to call the tool, and the tool returns every
failed rule by name.  The image renderer is the only tool that writes a file,
and it writes only under ``data/renders`` with a name derived from the brief.

``publish_or_simulate`` deliberately lives in another module and is **not**
decorated with ``@tool``: no model may approve or publish its own work.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Literal, Mapping

from langchain_core.tools import tool
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from contentos.contracts import JudgeResult
from contentos.evals.gate import GateContext, Rubric, run_gate
from contentos.evals.judges import JudgeError, criteria_for, make_agent_judge
from contentos.profiles import ProfileError, load_profile
from contentos.settings import PROJECT_ROOT, env_float, env_str
from contentos.tools.errors import ToolError, fail, ok
from contentos.validators import (
    CheckResult,
    calculate_rate as _calculate_rate,
    image_metadata,
    validate_caption as _validate_caption,
    validate_hook as _validate_hook,
    validate_image as _validate_image,
    validate_sources as _validate_sources,
)

Theme = Literal["midnight", "sand"]
Layout = Literal["headline", "checklist", "split"]

RENDER_ROOT = PROJECT_ROOT / "data" / "renders"

#: WCAG AA for normal text.  A palette below this never reaches the publish file.
MIN_CONTRAST_RATIO = 4.5

_THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "midnight": {
        "background": (11, 61, 92),
        "foreground": (247, 244, 235),
        "accent": (242, 193, 78),
    },
    "sand": {
        "background": (242, 232, 210),
        "foreground": (30, 41, 59),
        "accent": (176, 90, 52),
    },
}


def _platform_or_error(platform: str) -> tuple[Any | None, dict[str, Any] | None]:
    try:
        return load_profile(platform), None  # type: ignore[arg-type]
    except (ProfileError, ValueError) as exc:
        return None, fail(
            ToolError(
                "invalid_input",
                f"unknown platform {platform!r}; choose linkedin or instagram",
                details={"platform": platform},
            )
        )


def _validation_payload(
    tool_name: str,
    results: list[CheckResult],
    **extra: Any,
) -> dict[str, Any]:
    checks = [result.as_dict() for result in results]
    data = {
        "tool": tool_name,
        "passed": all(result.passed for result in results),
        "checks": checks,
        "failed_checks": [result.name for result in results if not result.passed],
    }
    data.update(extra)
    return ok(data)


def _safe_project_path(path: str | Path) -> Path:
    """Resolve a path and refuse anything outside the project root."""
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    resolved = candidate.resolve()
    if not resolved.is_relative_to(PROJECT_ROOT):
        raise ValueError(f"path is outside the project: {path}")
    return resolved


# ---------------------------------------------------------------------------
# Deterministic validation tools
# ---------------------------------------------------------------------------


def validate_sources_report(research: dict, *, min_domains: int = 2) -> dict[str, Any]:
    """Validate a whole ResearchResult-shaped object."""
    if min_domains < 1:
        return fail(ToolError("invalid_input", "min_domains must be at least 1"))
    results = _validate_sources(research, min_domains=min_domains)
    return _validation_payload("validate_sources", results, min_domains=min_domains)


def validate_hook_report(hook: dict, platform: str) -> dict[str, Any]:
    """Validate hook candidates against the platform profile."""
    profile, error = _platform_or_error(platform)
    if error:
        return error
    assert profile is not None
    results = _validate_hook(hook, profile)
    return _validation_payload(
        "validate_hook", results, platform=profile.id, profile_version=profile.profile_version
    )


def validate_caption_report(
    caption: dict,
    platform: str,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Validate a caption against the platform profile and supplied source ids."""
    profile, error = _platform_or_error(platform)
    if error:
        return error
    assert profile is not None
    results = _validate_caption(caption, profile, source_ids=source_ids)
    return _validation_payload(
        "validate_caption",
        results,
        platform=profile.id,
        profile_version=profile.profile_version,
    )


def validate_image_report(
    path: str,
    platform: str,
    expected_hash: str | None = None,
) -> dict[str, Any]:
    """Validate one image file on disk.  A bad image is a report, not a crash."""
    profile, error = _platform_or_error(platform)
    if error:
        return error
    assert profile is not None
    try:
        safe_path = _safe_project_path(path)
    except (OSError, ValueError) as exc:
        return fail(ToolError("invalid_input", str(exc), details={"path": str(path)}))

    results = _validate_image(safe_path, profile, expected_hash=expected_hash)
    metadata: dict[str, Any] | None = None
    if safe_path.is_file():
        try:
            metadata = image_metadata(safe_path)
        except (OSError, UnidentifiedImageError):
            metadata = None
    extra: dict[str, Any] = {
        "platform": profile.id,
        "profile_version": profile.profile_version,
        "path": safe_path.relative_to(PROJECT_ROOT).as_posix(),
    }
    if metadata:
        extra["metadata"] = metadata
    return _validation_payload("validate_image", results, **extra)


@tool(parse_docstring=True)
def validate_sources(research: dict, min_domains: int = 2) -> dict:
    """Validate research sources, claim traceability and source independence.

    Use when the Researcher has assembled summary, ideas, claims and sources and
    needs the deterministic evidence checks before the evidence gate.
    Do not use to judge relevance or writing quality, and do not use it to
    invent a missing source.

    Args:
        research: A ResearchResult-shaped object with summary, ideas, claims and sources.
        min_domains: Minimum number of independent domains, at least 1.
    """
    return validate_sources_report(research, min_domains=min_domains)


@tool(parse_docstring=True)
def validate_hook(hook: dict, platform: str) -> dict:
    """Validate three hook candidates against the platform profile.

    Use when the Hook Writer has a complete HookResult-shaped candidate.
    Do not use to choose a hook, to rewrite one, or to judge originality.

    Args:
        hook: A HookResult-shaped object with three candidates and a selected hook.
        platform: Either linkedin or instagram.
    """
    return validate_hook_report(hook, platform)


@tool(parse_docstring=True)
def validate_caption(caption: dict, platform: str, source_ids: list[str] | None = None) -> dict:
    """Validate a caption's length, hashtags, emoji, CTA and banned terms.

    Use when the Script Writer has a complete CaptionResult-shaped candidate.
    Do not use to check factual accuracy or tone; those belong to the judge.

    Args:
        caption: A CaptionResult-shaped object with hook, body, hashtags, cta and claim ids.
        platform: Either linkedin or instagram.
        source_ids: The source ids the caption is allowed to cite, if known.
    """
    return validate_caption_report(caption, platform, source_ids=source_ids)


@tool(parse_docstring=True)
def validate_image(path: str, platform: str, expected_hash: str | None = None) -> dict:
    """Validate an image file's format, exact size, byte limit and hash.

    Use when the Designer has rendered an asset and needs the visual code checks.
    Do not use to judge composition or brand fit; the vision/text judge does that.

    Args:
        path: A path inside the project, such as data/renders/post.jpg.
        platform: Either linkedin or instagram.
        expected_hash: The sha256 the designer declared, if one was declared.
    """
    return validate_image_report(path, platform, expected_hash=expected_hash)


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


def calculate_rate_value(
    numerator: float | None,
    denominator: float | None,
    *,
    label: str = "rate",
) -> dict[str, Any]:
    """Compute a rate with explicit null handling for undefined inputs."""
    if isinstance(numerator, bool) or isinstance(denominator, bool):
        return fail(ToolError("invalid_input", "numerator and denominator must be numbers"))
    if numerator is not None and numerator < 0:
        return fail(ToolError("invalid_input", "numerator must not be negative"))
    if denominator is not None and denominator < 0:
        return fail(ToolError("invalid_input", "denominator must not be negative"))
    if not label or len(label) > 60:
        return fail(ToolError("invalid_input", "label must be 1-60 characters"))
    return ok(_calculate_rate(numerator, denominator, label=label))


@tool(parse_docstring=True)
def calculate_rate(numerator: float | None, denominator: float | None, label: str = "rate") -> dict:
    """Calculate a rate and its percentage, or explain why it is undefined.

    Use when an analytics comparison needs an exact ratio, especially when the
    denominator may be zero or missing.
    Do not use to invent a missing metric or to compare two rates by relative
    percent; compare the returned percentage points instead.

    Args:
        numerator: The top of the ratio, such as clicks.
        denominator: The bottom of the ratio, such as impressions.
        label: A short human-readable name for the metric.
    """
    return calculate_rate_value(numerator, denominator, label=label)


# ---------------------------------------------------------------------------
# LLM judge tool
# ---------------------------------------------------------------------------


def judge_candidate(
    agent: str,
    candidate: dict,
    *,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
    judge: Any | None = None,
) -> dict[str, Any]:
    """Ask the separate judge model for a 1-5 score on a finished candidate."""
    try:
        criteria = criteria_for(agent)
    except JudgeError as exc:
        return fail(ToolError("invalid_input", str(exc), details={"agent": agent}))
    if not 1 <= min_score <= 5:
        return fail(ToolError("invalid_input", "min_score must be between 1 and 5"))

    if judge is None:
        try:
            judge = make_agent_judge(agent)
        except (JudgeError, ValueError) as exc:
            return fail(ToolError("judge_error", str(exc), details={"agent": agent}))

    rubric = Rubric(
        agent=agent,
        criteria=criteria,
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )
    context = GateContext(
        inputs={"agent": agent, "brief": brief, "evidence": evidence},
        reference_outputs={},
        fixtures={},
    )
    result = run_gate(candidate, [], rubric, context=context)
    if result.failure_kind == "judge_error":
        return fail(
            ToolError(
                "judge_error",
                "; ".join(result.feedback) or "judge failed closed",
                details={"agent": agent},
            )
        )

    judge_result: JudgeResult | None = result.judge
    data: dict[str, Any] = {
        "agent": agent,
        "passed": result.passed,
        "criteria": list(criteria),
        "min_score": min_score,
        "feedback": list(result.feedback),
    }
    if judge_result is not None:
        data.update(
            {
                "scores": dict(judge_result.scores),
                "reasons": dict(judge_result.reasons),
                "fix_instructions": list(judge_result.fix_instructions),
            }
        )
    return ok(data)


@tool(parse_docstring=True)
def judge_quality(
    agent: str,
    candidate: dict,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> dict:
    """Score a finished candidate with the separate judge model, 1-5 per criterion.

    Use when the Manager needs a second, independent opinion on a completed
    stage before routing it onward.
    Do not use to approve publishing, to rewrite the candidate, or to replace
    the agent's own gate.

    Args:
        agent: One of researcher, hook-writer, script-writer, designer, analyst,
            manager, publisher or end-to-end.
        candidate: The finished candidate object.
        brief: The creator's brief, for relevance scoring.
        evidence: The research evidence the candidate should be grounded in.
        min_score: The lowest acceptable score per criterion, 1-5.
    """
    return judge_candidate(
        agent, candidate, brief=brief, evidence=evidence, min_score=min_score
    )


# ---------------------------------------------------------------------------
# Pillow renderer
# ---------------------------------------------------------------------------


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Any, width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _font(size: int) -> Any:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow has no size argument
        return ImageFont.load_default()


def _linear_channel(value: int) -> float:
    channel = value / 255
    if channel <= 0.03928:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _luminance(colour: tuple[int, int, int]) -> float:
    red, green, blue = colour
    return (
        0.2126 * _linear_channel(red)
        + 0.7152 * _linear_channel(green)
        + 0.0722 * _linear_channel(blue)
    )


def contrast_ratio(
    foreground: tuple[int, int, int], background: tuple[int, int, int]
) -> float:
    """WCAG 2.1 contrast ratio between two sRGB colours."""
    high, low = sorted(
        (_luminance(foreground), _luminance(background)), reverse=True
    )
    return (high + 0.05) / (low + 0.05)


def _wrap_panel(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: Any,
    width: int,
    *,
    max_lines: int | None = None,
) -> list[str]:
    lines = _wrap(draw, text, font, width)
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
    return lines


def _checklist_items(subtext: str) -> list[str]:
    items = [
        item.strip(" -•\t")
        for item in re.split(r"[|\n]+", subtext)
        if item.strip(" -•\t")
    ]
    return items[:3]


def _draw_headline(
    draw: ImageDraw.ImageDraw,
    image: Image.Image,
    palette: Mapping[str, tuple[int, int, int]],
    *,
    headline: str,
    subtext: str,
) -> None:
    width, height = image.size
    margin = int(width * 0.09)
    inner = width - margin * 2
    title_font = _font(max(28, int(width * 0.062)))
    body_font = _font(max(18, int(width * 0.032)))

    title_lines = _wrap(draw, headline, title_font, inner)
    body_lines = _wrap(draw, subtext, body_font, inner) if subtext else []
    line_height = int(title_font.size * 1.18)
    body_line_height = int(body_font.size * 1.35)
    total = len(title_lines) * line_height + (
        len(body_lines) * body_line_height + int(height * 0.04) if body_lines else 0
    )
    y = max(margin, (height - total) // 2)

    draw.rectangle(
        [
            margin,
            y - int(height * 0.05),
            margin + int(width * 0.12),
            y - int(height * 0.035),
        ],
        fill=palette["accent"],
    )
    for line in title_lines:
        draw.text((margin, y), line, font=title_font, fill=palette["foreground"])
        y += line_height
    if body_lines:
        y += int(height * 0.04)
        for line in body_lines:
            draw.text((margin, y), line, font=body_font, fill=palette["foreground"])
            y += body_line_height


def _draw_checklist(
    draw: ImageDraw.ImageDraw,
    image: Image.Image,
    palette: Mapping[str, tuple[int, int, int]],
    *,
    headline: str,
    subtext: str,
) -> None:
    width, height = image.size
    margin = int(width * 0.09)
    inner = width - margin * 2
    title_font = _font(max(28, int(width * 0.058)))
    body_font = _font(max(18, int(width * 0.036)))

    title_lines = _wrap_panel(draw, headline, title_font, inner, max_lines=3)
    line_height = int(title_font.size * 1.2)
    y = margin + int(height * 0.04)
    draw.rectangle(
        [margin, y, margin + int(width * 0.14), y + max(6, int(height * 0.012))],
        fill=palette["accent"],
    )
    y += int(height * 0.035)
    for line in title_lines:
        draw.text((margin, y), line, font=title_font, fill=palette["foreground"])
        y += line_height

    items = _checklist_items(subtext)
    if not items:
        return
    y += int(height * 0.06)
    bullet = max(8, int(width * 0.018))
    item_gap = int(height * 0.035)
    for item in items:
        draw.rectangle(
            [margin, y + int(body_font.size * 0.35), margin + bullet, y + int(body_font.size * 0.35) + bullet],
            fill=palette["accent"],
        )
        lines = _wrap_panel(draw, item, body_font, inner - bullet - int(width * 0.03), max_lines=3)
        for line in lines:
            draw.text(
                (margin + bullet + int(width * 0.03), y),
                line,
                font=body_font,
                fill=palette["foreground"],
            )
            y += int(body_font.size * 1.35)
        y += item_gap


def _draw_split(
    draw: ImageDraw.ImageDraw,
    image: Image.Image,
    palette: Mapping[str, tuple[int, int, int]],
    *,
    headline: str,
    subtext: str,
) -> None:
    width, height = image.size
    margin = int(width * 0.09)
    inner = width - margin * 2
    title_font = _font(max(28, int(width * 0.064)))
    body_font = _font(max(18, int(width * 0.032)))

    title_lines = _wrap_panel(draw, headline, title_font, inner, max_lines=4)
    line_height = int(title_font.size * 1.18)
    y = margin + int(height * 0.02)
    draw.rectangle(
        [margin, y, margin + int(width * 0.16), y + max(8, int(height * 0.014))],
        fill=palette["accent"],
    )
    y += int(height * 0.045)
    for line in title_lines:
        draw.text((margin, y), line, font=title_font, fill=palette["foreground"])
        y += line_height

    if not subtext:
        return
    body_lines = _wrap_panel(draw, subtext, body_font, inner - int(width * 0.06), max_lines=5)
    if not body_lines:
        return
    panel_pad = int(width * 0.045)
    panel_height = len(body_lines) * int(body_font.size * 1.35) + panel_pad * 2
    panel_top = height - margin - panel_height
    draw.rounded_rectangle(
        [margin, panel_top, width - margin, panel_top + panel_height],
        radius=int(width * 0.02),
        fill=palette["foreground"],
    )
    text_y = panel_top + panel_pad
    for line in body_lines:
        draw.text(
            (margin + panel_pad, text_y),
            line,
            font=body_font,
            fill=palette["background"],
        )
        text_y += int(body_font.size * 1.35)


def render_post(
    headline: str,
    subtext: str,
    platform: str,
    *,
    theme: Theme = "midnight",
    layout: Layout = "headline",
) -> dict[str, Any]:
    """Render a deterministic text card with Pillow at the profile's exact size."""
    profile, error = _platform_or_error(platform)
    if error:
        return error
    assert profile is not None

    clean_headline = (headline or "").strip()
    clean_subtext = (subtext or "").strip()
    if not 1 <= len(clean_headline) <= 120:
        return fail(ToolError("invalid_input", "headline must be 1-120 characters"))
    if len(clean_subtext) > 300:
        return fail(ToolError("invalid_input", "subtext must be at most 300 characters"))
    palette = _THEMES.get(theme)
    if palette is None:
        return fail(
            ToolError(
                "invalid_input",
                f"unknown theme {theme!r}; choose midnight or sand",
                details={"theme": theme},
            )
        )
    if layout not in {"headline", "checklist", "split"}:
        return fail(
            ToolError(
                "invalid_input",
                f"unknown layout {layout!r}; choose headline, checklist or split",
                details={"layout": layout},
            )
        )

    ratio = contrast_ratio(palette["foreground"], palette["background"])
    if ratio < MIN_CONTRAST_RATIO:
        return fail(
            ToolError(
                "low_contrast",
                f"contrast ratio {ratio:.2f} is below {MIN_CONTRAST_RATIO}",
                details={"theme": theme, "contrast_ratio": round(ratio, 2)},
            )
        )

    width, height = profile.image_width, profile.image_height
    image = Image.new("RGB", (width, height), palette["background"])
    draw = ImageDraw.Draw(image)
    painter = {
        "headline": _draw_headline,
        "checklist": _draw_checklist,
        "split": _draw_split,
    }[layout]
    painter(
        draw,
        image,
        palette,
        headline=clean_headline,
        subtext=clean_subtext,
    )

    digest = hashlib.sha256(
        f"{platform}|{theme}|{layout}|{clean_headline}|{clean_subtext}".encode("utf-8")
    ).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "-", clean_headline.casefold()).strip("-")[:40] or "post"
    RENDER_ROOT.mkdir(parents=True, exist_ok=True)
    stem = f"{profile.id}-{layout}-{slug}-{digest}"
    master = RENDER_ROOT / f"{stem}.png"
    output = RENDER_ROOT / f"{stem}.jpg"
    try:
        image.save(master, format="PNG")
        image.save(output, format="JPEG", quality=90, optimize=True)
    except OSError as exc:
        return fail(ToolError("render_failed", f"could not save the render: {exc}"))

    metadata = image_metadata(output)
    return ok(
        {
            "asset_path": output.relative_to(PROJECT_ROOT).as_posix(),
            "master_path": master.relative_to(PROJECT_ROOT).as_posix(),
            "platform": profile.id,
            "profile_version": profile.profile_version,
            "width": metadata["width"],
            "height": metadata["height"],
            "format": metadata["format"],
            "bytes": metadata["bytes"],
            "sha256": metadata["sha256"],
            "layout": layout,
            "theme": theme,
            "contrast_ratio": round(ratio, 2),
        }
    )


@tool(parse_docstring=True)
def render_template(
    headline: str,
    subtext: str,
    platform: str,
    theme: Theme = "midnight",
    layout: Layout = "headline",
) -> dict:
    """Render a text card as a platform-sized JPEG using Pillow.

    Use when the Designer needs a real, local asset before validate_image runs.
    Do not use for photographs, logos or generative art; this is a deterministic
    text template, not an image provider.

    Args:
        headline: The short main line, 1-120 characters.
        subtext: Optional supporting line, at most 300 characters.
        platform: Either linkedin or instagram.
        theme: Either midnight or sand.
        layout: headline (centered), checklist (three short items) or split (inverted panel).
    """
    return render_post(
        headline, subtext, platform, theme=theme, layout=layout
    )
