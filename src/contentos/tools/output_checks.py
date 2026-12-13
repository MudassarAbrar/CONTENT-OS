"""Output checks for tools: catch a plausible but wrong "success".

A readable error and a crash are obvious.  The dangerous failure is a tool that
returns ``{"ok": True}`` with a wrong number, a duplicate URL or a rendered file
of the wrong size.  ``check_tool_output`` recomputes the cheap invariants from
the tool's arguments and the filesystem.  ``guard_tool_result`` runs it inside
the graph, so a silently wrong result is replaced by ``output_check_failed``
before the model can act on it.

The checks are intentionally not a second implementation of the business logic.
They verify the envelope, arithmetic, URL shape, file metadata and internal
consistency - the mistakes a wrapper or a fake typically makes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

from langchain_core.messages import ToolMessage

from contentos.evals.judges import JudgeError, criteria_for
from contentos.profiles import load_profile
from contentos.settings import PROJECT_ROOT
from contentos.tools.content import MIN_CONTRAST_RATIO, RENDER_ROOT
from contentos.tools.errors import ErrorCode, ToolError, fail
from contentos.tools.web import MAX_FETCH_BYTES
from contentos.validators import CheckResult, image_metadata

MAX_TOOL_OUTPUT_CHARS = 12_000


def _ok(name: str, detail: str) -> CheckResult:
    return CheckResult(name=name, passed=True, detail=detail)


def _fail(name: str, detail: str) -> CheckResult:
    return CheckResult(name=name, passed=False, detail=detail)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_envelope(payload: Any) -> list[CheckResult]:
    if not isinstance(payload, Mapping):
        return [_fail("output.envelope", "tool output is not a JSON object")]
    if not isinstance(payload.get("ok"), bool):
        return [_fail("output.envelope", "tool output has no boolean 'ok'")]
    if payload["ok"]:
        if "data" not in payload:
            return [_fail("output.envelope", "successful output has no 'data'")]
        return [_ok("output.envelope", "typed success envelope")]

    error = payload.get("error")
    if not isinstance(error, Mapping):
        return [_fail("output.envelope", "failed output has no error object")]
    code = error.get("code")
    allowed = set(ErrorCode.__args__)  # type: ignore[attr-defined]
    problems = []
    if code not in allowed:
        problems.append(f"unknown error code {code!r}")
    if not str(error.get("message") or "").strip():
        problems.append("error has no message")
    if not isinstance(error.get("retryable"), bool):
        problems.append("error has no boolean retryable")
    if problems:
        return [_fail("output.envelope", "; ".join(problems))]
    return [_ok("output.envelope", f"typed error {code}")]


def _check_search(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    results = data.get("results") if isinstance(data, Mapping) else None
    if not isinstance(results, list):
        return [_fail("search.results", "results is not a list")]
    expected_query = str(args.get("query", "")).strip()
    checks = [
        _ok("search.query", "query echoed unchanged")
        if data.get("query") == expected_query
        else _fail("search.query", "query does not match the request")
    ]
    max_results = int(args.get("max_results", 5))
    checks.append(
        _ok("search.count", f"{len(results)} results")
        if 1 <= len(results) <= max_results
        else _fail("search.count", f"{len(results)} results outside 1-{max_results}")
    )

    urls: list[str] = []
    bad: list[str] = []
    for index, item in enumerate(results):
        if not isinstance(item, Mapping):
            bad.append(f"[{index}] is not an object")
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title:
            bad.append(f"[{index}] has no title")
        parsed = urlparse(url)
        if parsed.scheme.casefold() not in {"http", "https"} or not parsed.netloc:
            bad.append(f"[{index}] is not an http(s) URL")
        urls.append(url)
        score = item.get("score")
        if score is not None and (not _is_number(score) or not 0 <= float(score) <= 1):
            bad.append(f"[{index}] score is outside 0-1")
    checks.append(
        _ok("search.items", "every result has a title and a public URL")
        if not bad
        else _fail("search.items", "; ".join(bad))
    )
    checks.append(
        _ok("search.unique", "no duplicate result URLs")
        if len(urls) == len(set(urls))
        else _fail("search.unique", "duplicate result URLs")
    )
    return checks


def _check_fetch(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("fetch.data", "data is not an object")]
    requested = str(args.get("url", "")).strip()
    checks = [
        _ok("fetch.requested_url", "requested URL echoed")
        if data.get("requested_url") == requested
        else _fail("fetch.requested_url", "requested URL does not match")
    ]
    parsed = urlparse(str(data.get("url") or ""))
    checks.append(
        _ok("fetch.final_url", "final URL is http(s)")
        if parsed.scheme.casefold() in {"http", "https"} and parsed.netloc
        else _fail("fetch.final_url", "final URL is not http(s)")
    )
    text = data.get("text")
    checks.append(
        _ok("fetch.text", f"{len(text)} characters")
        if isinstance(text, str) and bool(text.strip())
        else _fail("fetch.text", "text is missing or empty")
    )
    if isinstance(text, str):
        checks.append(
            _ok("fetch.characters", "characters matches text length")
            if data.get("characters") == len(text)
            else _fail("fetch.characters", "characters does not match text length")
        )
    bytes_read = data.get("bytes_read")
    checks.append(
        _ok("fetch.bytes", f"{bytes_read} bytes within the cap")
        if isinstance(bytes_read, int)
        and 0 < bytes_read <= MAX_FETCH_BYTES
        else _fail("fetch.bytes", "bytes_read is outside the download cap")
    )
    checks.append(
        _ok("fetch.truncated", "truncated flag is boolean")
        if isinstance(data.get("truncated"), bool)
        else _fail("fetch.truncated", "truncated flag is not boolean")
    )
    if isinstance(text, str) and isinstance(data.get("truncated"), bool):
        checks.append(
            _ok("fetch.limit", "text and truncation agree")
            if not (len(text) > 0 and not data["truncated"] and bytes_read == MAX_FETCH_BYTES)
            else _fail("fetch.limit", "hit the byte cap but did not mark the result truncated")
        )
    return checks


def _check_browse(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("browse.data", "data is not an object")]
    requested = str(args.get("url", "")).strip()
    checks = [
        _ok("browse.requested_url", "requested URL echoed")
        if data.get("requested_url") == requested
        else _fail("browse.requested_url", "requested URL does not match"),
    ]
    parsed = urlparse(str(data.get("url") or ""))
    checks.append(
        _ok("browse.final_url", "final URL is http(s)")
        if parsed.scheme.casefold() in {"http", "https"} and parsed.netloc
        else _fail("browse.final_url", "final URL is not http(s)")
    )
    text = data.get("text")
    checks.append(
        _ok("browse.text", f"{len(text)} characters")
        if isinstance(text, str) and bool(text.strip())
        else _fail("browse.text", "text is missing or empty")
    )
    if isinstance(text, str):
        checks.append(
            _ok("browse.characters", "characters matches text length")
            if data.get("characters") == len(text)
            else _fail("browse.characters", "characters does not match text length")
        )
    checks.append(
        _ok("browse.read_only", "the browser performed a read-only request")
        if data.get("read_only") is True
        else _fail("browse.read_only", "read_only is not true")
    )
    checks.append(
        _ok("browse.robots", "robots.txt allowed the read")
        if data.get("robots") == "allowed"
        else _fail("browse.robots", "robots decision is missing or not allowed")
    )
    host = str(data.get("host") or "").casefold()
    checks.append(
        _ok("browse.blocked_platform", "host is not LinkedIn or Instagram")
        if host not in {"linkedin.com", "www.linkedin.com", "instagram.com", "www.instagram.com"}
        and not host.endswith(".linkedin.com")
        and not host.endswith(".instagram.com")
        else _fail("browse.blocked_platform", "host is a never-browse platform")
    )
    return checks


def _check_validation(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("validation.data", "data is not an object")]
    items = data.get("checks")
    if not isinstance(items, list) or not items:
        return [_fail("validation.checks", "checks is not a non-empty list")]
    parsed: list[Mapping[str, Any]] = []
    problems: list[str] = []
    names: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            problems.append(f"[{index}] is not an object")
            continue
        if not isinstance(item.get("passed"), bool):
            problems.append(f"[{index}] has no boolean passed")
        if not str(item.get("detail") or "").strip():
            problems.append(f"[{index}] has no detail")
        names.append(str(item.get("name") or ""))
        parsed.append(item)
    if len(names) != len(set(names)):
        problems.append("duplicate check names")
    failed = [item.get("name") for item in parsed if not item.get("passed")]
    return [
        _ok("validation.checks", f"{len(parsed)} readable checks")
        if not problems
        else _fail("validation.checks", "; ".join(problems)),
        _ok("validation.consistency", "passed equals all(checks)")
        if data.get("passed") == all(item.get("passed") for item in parsed)
        else _fail("validation.consistency", "passed contradicts the individual checks"),
        _ok("validation.failed", "failed_checks matches the report")
        if data.get("failed_checks") == failed
        else _fail("validation.failed", "failed_checks does not match the checks"),
    ]


def _check_rate(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("rate.data", "rate output is not an object")]
    numerator = args.get("numerator")
    denominator = args.get("denominator")
    value = data.get("value")
    percent = data.get("percent")
    reason = data.get("reason")

    if numerator is None or denominator is None or denominator == 0:
        checks = [
            _ok("rate.null", "undefined rate is null")
            if value is None and percent is None
            else _fail("rate.null", "undefined rate must stay null"),
            _ok("rate.reason", "undefined rate explains why")
            if str(reason or "").strip()
            else _fail("rate.reason", "undefined rate has no reason"),
        ]
        return checks

    if not _is_number(numerator) or not _is_number(denominator):
        return [_fail("rate.numbers", "numerator or denominator is not a number")]
    expected = float(numerator) / float(denominator)
    checks = [
        _ok("rate.value", "value matches numerator/denominator")
        if _is_number(value) and abs(float(value) - expected) <= 1e-6
        else _fail("rate.value", "value does not match numerator/denominator"),
        _ok("rate.percent", "percent matches value * 100")
        if _is_number(percent) and abs(float(percent) - expected * 100) <= 1e-4
        else _fail("rate.percent", "percent does not match value * 100"),
        _ok("rate.reason", "defined rate has no reason")
        if reason is None
        else _fail("rate.reason", "defined rate must not carry a failure reason"),
    ]
    return checks


def _check_render(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("render.data", "render output is not an object")]
    path = RENDER_ROOT / Path(str(data.get("asset_path") or "")).name
    if not path.is_file():
        return [_fail("render.file", "rendered file does not exist")]
    try:
        metadata = image_metadata(path)
        profile = load_profile(str(args.get("platform", "")))  # type: ignore[arg-type]
    except Exception as exc:  # bad platform or unreadable file
        return [_fail("render.read", f"cannot inspect the render: {exc}")]

    results = [
        _ok("render.size", f"{metadata['width']}x{metadata['height']}")
        if (metadata["width"], metadata["height"])
        == (profile.image_width, profile.image_height)
        else _fail("render.size", "render does not match the platform size"),
        _ok("render.declared_size", "declared size matches the file")
        if (data.get("width"), data.get("height"))
        == (metadata["width"], metadata["height"])
        else _fail("render.declared_size", "declared size does not match the file"),
        _ok("render.format", f"{metadata['format']} JPEG")
        if metadata["format"].casefold() == profile.format.casefold()
        else _fail("render.format", "render is not in the publish format"),
        _ok("render.hash", "declared hash matches the file")
        if data.get("sha256") == metadata["sha256"]
        else _fail("render.hash", "declared hash does not match the file"),
        _ok("render.bytes", "declared byte count matches")
        if data.get("bytes") == metadata["bytes"]
        else _fail("render.bytes", "declared byte count does not match"),
    ]

    layout = data.get("layout")
    if layout is not None:
        in_name = f"-{layout}-" in path.name
        results.append(
            _ok("render.layout", f"layout {layout!r} matches the file name")
            if in_name
            else _fail("render.layout", "declared layout is not in the file name")
        )

    ratio = data.get("contrast_ratio")
    if ratio is not None:
        try:
            ratio_value = float(ratio)
        except (TypeError, ValueError):
            ratio_value = 0.0
        results.append(
            _ok("render.contrast", f"contrast {ratio_value:.2f} >= {MIN_CONTRAST_RATIO}")
            if ratio_value >= MIN_CONTRAST_RATIO
            else _fail("render.contrast", "declared contrast is below the minimum")
        )

    master_path = data.get("master_path")
    if master_path is not None:
        master = RENDER_ROOT / Path(str(master_path)).name
        try:
            master_meta = image_metadata(master)
        except Exception as exc:
            results.append(_fail("render.master", f"cannot inspect the PNG master: {exc}"))
        else:
            results.append(
                _ok("render.master", f"PNG master {master_meta['width']}x{master_meta['height']}")
                if (master_meta["width"], master_meta["height"])
                == (metadata["width"], metadata["height"])
                and master_meta["format"] == "PNG"
                else _fail("render.master", "PNG master is missing or the wrong size")
            )
    return results


def _check_image(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("image.data", "image output is not an object")]
    checks = data.get("checks")
    passed = data.get("passed")
    if not isinstance(checks, list) or not checks or not isinstance(passed, bool):
        return [_fail("image.report", "image report is incomplete")]
    consistency = passed == all(
        isinstance(item, Mapping) and item.get("passed") is True for item in checks
    )
    results = [
        _ok("image.consistency", "passed equals all(checks)")
        if consistency
        else _fail("image.consistency", "passed contradicts the image checks")
    ]
    if passed:
        metadata = data.get("metadata")
        try:
            profile = load_profile(str(args.get("platform", "")))  # type: ignore[arg-type]
        except Exception as exc:
            return results + [_fail("image.platform", f"unknown platform: {exc}")]
        if not isinstance(metadata, Mapping):
            return results + [_fail("image.metadata", "passing image has no metadata")]
        results.append(
            _ok("image.size", f"{metadata.get('width')}x{metadata.get('height')}")
            if (metadata.get("width"), metadata.get("height"))
            == (profile.image_width, profile.image_height)
            else _fail("image.size", "passing image has the wrong size")
        )
        path = data.get("path")
        try:
            actual = image_metadata(PROJECT_ROOT / str(path))
        except Exception as exc:
            return results + [_fail("image.file", f"passing image cannot be read: {exc}")]
        results.append(
            _ok("image.hash", "reported hash matches the file")
            if metadata.get("sha256") == actual["sha256"]
            and metadata.get("bytes") == actual["bytes"]
            else _fail("image.hash", "reported image metadata does not match the file")
        )
    return results


def _check_judge(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("judge.data", "judge output is not an object")]
    agent = str(args.get("agent", ""))
    try:
        criteria = set(criteria_for(agent))
    except JudgeError:
        return [_fail("judge.agent", f"unknown agent {agent!r}")]
    scores = data.get("scores")
    reasons = data.get("reasons")
    if not isinstance(scores, Mapping) or not isinstance(reasons, Mapping):
        return [_fail("judge.shape", "scores or reasons is not an object")]
    if set(scores) != criteria:
        return [_fail("judge.criteria", "scores do not cover the exact criteria")]
    if set(reasons) != criteria:
        return [_fail("judge.reasons", "reasons do not cover the exact criteria")]

    problems: list[str] = []
    for criterion in criteria:
        score = scores.get(criterion)
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
            problems.append(f"{criterion} score is not 1-5")
        if not str(reasons.get(criterion) or "").strip():
            problems.append(f"{criterion} reason is empty")
    checks = [
        _ok("judge.scores", "every score is 1-5 with a reason")
        if not problems
        else _fail("judge.scores", "; ".join(problems))
    ]

    passed = data.get("passed")
    min_score = int(args.get("min_score", 4))
    expected_pass = all(int(score) >= min_score for score in scores.values())
    checks.append(
        _ok("judge.verdict", "passed matches the scores and minimum")
        if isinstance(passed, bool) and (not passed or passed == expected_pass)
        else _fail("judge.verdict", "passed does not match the scores and minimum")
    )
    return checks


def _check_rag(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("rag.data", "data is not an object")]
    passages = data.get("passages")
    count = data.get("count")
    missing = data.get("missing")
    checks: list[CheckResult] = []
    expected_query = str(args.get("query", "")).strip()
    checks.append(
        _ok("rag.query", "query echoed unchanged")
        if data.get("query") == expected_query
        else _fail("rag.query", "query does not match the request")
    )
    checks.append(
        _ok("rag.missing", "missing flag matches the passage count")
        if isinstance(missing, bool)
        and isinstance(passages, list)
        and isinstance(count, int)
        and count == len(passages)
        and missing == (count == 0)
        else _fail("rag.missing", "missing/count/passages disagree")
    )
    if not isinstance(passages, list):
        return checks + [_fail("rag.passages", "passages is not a list")]
    checks.append(
        _ok("rag.count", f"{len(passages)} passages")
        if 0 <= len(passages) <= 8
        else _fail("rag.count", f"{len(passages)} passages exceeds 8")
    )
    bad: list[str] = []
    for index, item in enumerate(passages):
        if not isinstance(item, Mapping):
            bad.append(f"[{index}] is not an object")
            continue
        if not str(item.get("text") or "").strip():
            bad.append(f"[{index}] has no text")
        source = item.get("source")
        if not isinstance(source, str):
            bad.append(f"[{index}] source is not a string")
        page = item.get("page")
        if page is not None and (isinstance(page, bool) or not isinstance(page, int)):
            bad.append(f"[{index}] page is not an integer or null")
        score = item.get("score")
        if score is not None and not _is_number(score):
            bad.append(f"[{index}] score is not a number or null")
        if not isinstance(item.get("truncated"), bool):
            bad.append(f"[{index}] truncated is not a boolean")
    checks.append(
        _ok("rag.items", "every passage has text, a source and typed metadata")
        if not bad
        else _fail("rag.items", "; ".join(bad))
    )
    return checks


def _check_read_metrics(
    payload: Mapping[str, Any], args: Mapping[str, Any]
) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("metrics.data", "metrics output is not an object")]
    rows = data.get("rows")
    count = data.get("count")
    provenance = data.get("provenance")
    requested = str(args.get("campaign_id", "")).strip()
    checks = [
        _ok("metrics.campaign", "campaign id echoed")
        if data.get("campaign_id") == requested
        else _fail("metrics.campaign", "campaign id does not match the request")
    ]
    checks.append(
        _ok("metrics.count", f"{len(rows)} rows")
        if isinstance(rows, list)
        and isinstance(count, int)
        and count == len(rows)
        and 0 <= count <= 200
        else _fail("metrics.count", "count does not match the rows or exceeds the cap")
    )
    checks.append(
        _ok("metrics.empty", "empty flag matches the row count")
        if isinstance(data.get("empty"), bool)
        and isinstance(rows, list)
        and data["empty"] == (len(rows) == 0)
        else _fail("metrics.empty", "empty flag contradicts the rows")
    )
    if not isinstance(rows, list):
        return checks + [_fail("metrics.rows", "rows is not a list")]
    bad: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            bad.append(f"[{index}] is not an object")
            continue
        if row.get("campaign_id") != data.get("campaign_id"):
            bad.append(f"[{index}] belongs to another campaign")
        if not str(row.get("metric") or "").strip():
            bad.append(f"[{index}] has no metric")
        if not _is_number(row.get("value")):
            bad.append(f"[{index}] value is not a number")
    checks.append(
        _ok("metrics.rows", "every row is typed and scoped to the campaign")
        if not bad
        else _fail("metrics.rows", "; ".join(bad))
    )
    checks.append(
        _ok("metrics.provenance", "read-only provenance matches the rows")
        if isinstance(provenance, Mapping)
        and provenance.get("read_only") is True
        and provenance.get("row_count") == count
        and provenance.get("table") == "metrics"
        else _fail("metrics.provenance", "provenance is missing or not read-only")
    )
    return checks


def _check_metrics_csv(
    payload: Mapping[str, Any], args: Mapping[str, Any]
) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("metrics_csv.data", "CSV output is not an object")]
    rows = data.get("rows")
    count = data.get("count")
    provenance = data.get("provenance")
    if not isinstance(rows, list) or not isinstance(provenance, Mapping):
        return [_fail("metrics_csv.shape", "rows or provenance is missing")]
    checks = [
        _ok("metrics_csv.count", f"{len(rows)} rows")
        if isinstance(count, int) and count == len(rows) and count > 0
        else _fail("metrics_csv.count", "count does not match the rows")
    ]
    sha = str(provenance.get("sha256") or "")
    checks.append(
        _ok("metrics_csv.hash", "SHA-256 is present")
        if len(sha) == 64 and all(character in "0123456789abcdef" for character in sha)
        else _fail("metrics_csv.hash", "SHA-256 is missing or malformed")
    )
    size = provenance.get("bytes")
    checks.append(
        _ok("metrics_csv.bytes", f"{size} bytes")
        if isinstance(size, int) and 0 < size <= 2_000_000
        else _fail("metrics_csv.bytes", "byte count is missing or outside the cap")
    )
    checks.append(
        _ok("metrics_csv.provenance", "upload provenance matches the rows")
        if provenance.get("row_count") == count
        and provenance.get("upload") is True
        and provenance.get("read_only") is True
        else _fail("metrics_csv.provenance", "row_count, upload or read_only is wrong")
    )
    path = str(provenance.get("path") or "").replace("\\", "/")
    checks.append(
        _ok("metrics_csv.path", "the upload path stays inside data/uploads")
        if path.startswith("data/uploads/") and path.casefold().endswith(".csv")
        else _fail("metrics_csv.path", "the upload path is outside data/uploads")
    )
    expected = sorted(
        {
            "campaigns": sorted({str(row.get("campaign_id")) for row in rows}),
            "platforms": sorted({str(row.get("platform")) for row in rows}),
            "windows": sorted(
                {
                    f"{row.get('window_start')}..{row.get('window_end')}"
                    for row in rows
                }
            ),
        }.items()
    )
    checks.append(
        _ok("metrics_csv.scope", "campaigns, platforms and windows match the rows")
        if all(provenance.get(key) == value for key, value in expected)
        else _fail("metrics_csv.scope", "provenance scope does not match the rows")
    )
    return checks


def _check_compare_metrics(
    payload: Mapping[str, Any], args: Mapping[str, Any]
) -> list[CheckResult]:
    data = payload["data"]
    if not isinstance(data, Mapping):
        return [_fail("comparison.data", "comparison output is not an object")]
    comparisons = data.get("comparisons")
    skipped = data.get("skipped")
    if not isinstance(comparisons, list) or not isinstance(skipped, list):
        return [_fail("comparison.shape", "comparisons or skipped is not a list")]
    checks = [
        _ok("comparison.window", "window echoed unchanged")
        if data.get("window") == str(args.get("window", ""))
        else _fail("comparison.window", "window does not match the request")
    ]
    bad: list[str] = []
    for index, item in enumerate(comparisons):
        if not isinstance(item, Mapping):
            bad.append(f"[{index}] is not an object")
            continue
        current, previous = item.get("current"), item.get("previous")
        delta = item.get("delta_pp")
        if not (_is_number(current) and _is_number(previous) and _is_number(delta)):
            bad.append(f"[{index}] current/previous/delta is not numeric")
            continue
        if abs(float(delta) - round(float(current) - float(previous), 4)) > 1e-9:
            bad.append(f"[{index}] delta is not current minus previous")
        metric = str(item.get("metric") or "")
        if not metric.strip():
            bad.append(f"[{index}] has no metric")
        if not str(item.get("denominator") or "").strip():
            bad.append(f"[{index}] has no denominator")
        expected_unit = "pp" if metric.endswith("_rate") else "count"
        if item.get("unit") != expected_unit:
            bad.append(f"[{index}] unit is not {expected_unit}")
    checks.append(
        _ok("comparison.arithmetic", "every delta equals current minus previous")
        if not bad
        else _fail("comparison.arithmetic", "; ".join(bad))
    )
    skip_bad: list[str] = []
    for index, item in enumerate(skipped):
        if not isinstance(item, Mapping):
            skip_bad.append(f"[{index}] is not an object")
            continue
        if not str(item.get("metric") or "").endswith("_rate"):
            skip_bad.append(f"[{index}] is not a rate metric")
        if not str(item.get("reason") or "").strip():
            skip_bad.append(f"[{index}] has no reason")
    checks.append(
        _ok("comparison.skipped", "every skipped metric is a rate with a reason")
        if not skip_bad
        else _fail("comparison.skipped", "; ".join(skip_bad))
    )
    supplied = {
        str(row.get("metric") or "").strip()
        for row in args.get("rows") or ()
        if isinstance(row, Mapping)
    }
    reported = {
        str(item.get("metric") or "").strip()
        for item in comparisons + skipped
        if isinstance(item, Mapping)
    }
    checks.append(
        _ok("comparison.coverage", f"{len(supplied)} supplied metric(s) accounted for")
        if supplied and reported == supplied
        else _fail("comparison.coverage", "reported metrics do not match the supplied rows")
    )
    provenance = data.get("provenance")
    checks.append(
        _ok("comparison.provenance", "read-only counts match the result")
        if isinstance(provenance, Mapping)
        and provenance.get("read_only") is True
        and provenance.get("compared") == len(comparisons)
        and provenance.get("skipped") == len(skipped)
        and provenance.get("row_count") == len(args.get("rows") or ())
        else _fail("comparison.provenance", "provenance counts do not match the result")
    )
    return checks


_OUTPUT_CHECKS = {
    "search_topic": _check_search,
    "fetch_source": _check_fetch,
    "read_public_page": _check_browse,
    "validate_sources": _check_validation,
    "validate_hook": _check_validation,
    "validate_caption": _check_validation,
    "validate_image": _check_image,
    "calculate_rate": _check_rate,
    "render_template": _check_render,
    "judge_quality": _check_judge,
    "rag_tool": _check_rag,
    "read_metrics": _check_read_metrics,
    "load_metrics_csv": _check_metrics_csv,
    "compare_metrics": _check_compare_metrics,
}


def check_tool_output(
    tool_name: str,
    args: Mapping[str, Any],
    payload: Any,
) -> list[CheckResult]:
    """Return every output check for one tool, including the envelope check."""
    results = _check_envelope(payload)
    if isinstance(payload, Mapping) and not payload.get("ok"):
        return results
    checker = _OUTPUT_CHECKS.get(tool_name)
    if checker is None:
        return results + [_fail("output.registered", f"no output check for {tool_name!r}")]
    try:
        return results + checker(payload, args)
    except Exception as exc:  # a check that raises is a failed check
        return results + [_fail("output.check", f"check raised: {exc}")]


def _truncate(content: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(content) <= limit:
        return content
    removed = len(content) - limit
    return content[:limit] + f"\n...[truncated {removed} characters]"


def guard_tool_result(
    tool_name: str,
    args: Mapping[str, Any],
    message: ToolMessage,
    *,
    limit: int = MAX_TOOL_OUTPUT_CHARS,
) -> ToolMessage:
    """Run output checks and truncation on one ToolMessage."""
    content = message.content
    if isinstance(content, str):
        try:
            payload = json.loads(content)
        except json.JSONDecodeError:
            payload = None
        if payload is not None:
            failures = []
            if tool_name in _OUTPUT_CHECKS:
                failures = [
                    result for result in check_tool_output(tool_name, args, payload)
                    if not result.passed
                ]
            if failures:
                replacement = fail(
                    ToolError(
                        "output_check_failed",
                        f"{tool_name} returned a result that failed its output checks",
                        details={
                            "failures": [
                                f"{result.name}: {result.detail}" for result in failures
                            ]
                        },
                    )
                )
                content = json.dumps(replacement, ensure_ascii=False)
                message = message.model_copy(update={"content": content, "status": "error"})

    if isinstance(message.content, str):
        message = message.model_copy(update={"content": _truncate(message.content, limit)})
    return message


def check_registry_complete(tool_names: Sequence[str]) -> list[str]:
    """Return the names that have no output check (used by tests and the demo)."""
    return sorted(set(tool_names) - set(_OUTPUT_CHECKS))
