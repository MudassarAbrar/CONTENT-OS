"""B18 context-engineering helpers.

Every function here shrinks the input context that reaches a model while keeping
all information the gate, the judge and the agent actually need:

``focused_research(research)``
    Replace the full research JSON (sources, ideas, raw excerpts — ~1–4 KB) with
    a summary sentence + claims list (~100–300 chars). The gate validates sources
    *before* the agent runs, so the agent only needs the confirmed claims.

``focused_previous(previous, fields)``
    When a revision brief includes the previous draft, keep only the fields the
    gate named as failures.  An agent that passed hook and body but failed
    hashtags only needs to see hashtags from the prior attempt, not the entire
    CaptionResult JSON.

``truncate_source_notes(notes, max_chars)``
    Hard-cap the source-notes string passed to the Analyst so a large CSV export
    cannot fill the context window with untrusted external data.

``briefing_tokens_estimate(text)``
    A fast word-count-based estimate of the token cost of a brief string.
    1 token ≈ 0.75 words for English prose with structured lines.
    Used in the before/after report; never sent to a model.

``build_b18_report(before_records, after_records)``
    Read two lists of JsonlUsageLogger records (from ``read_usage_log``) and
    return a dict with the before/after table, token deltas and latency deltas.
    "Before" = fixture-selftest baseline (no focused research), "after" = same
    dev cases after the focused-research changes.
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Sequence

# ---------------------------------------------------------------------------
# Token-budget helpers
# ---------------------------------------------------------------------------

#: Empirical ratio for Plus-Jakarta / English mixed-structured text.
_WORDS_PER_TOKEN = 0.75
#: Hard cap for source-notes strings sent to the Analyst.
MAX_SOURCE_NOTES_CHARS = 1_200
#: Hard cap for a "previous draft" in a revision brief.
MAX_PREVIOUS_CHARS = 800


def briefing_tokens_estimate(text: str) -> int:
    """Fast, model-agnostic token estimate for a brief string.

    Uses ``len(text.split()) / 0.75`` rounded up.  Accurate to ±15% for the
    structured plain-text briefs used here.  Never call this in production path
    code; it is for the before/after report only.
    """
    words = len(str(text or "").split())
    return max(0, int(words / _WORDS_PER_TOKEN + 0.5))


# ---------------------------------------------------------------------------
# Focused research text
# ---------------------------------------------------------------------------


def focused_research(research: Mapping[str, Any] | str | None) -> str:
    """Return a compact research summary for the Hook and Script Writer briefs.

    Before (B17): full JSON including sources list with URLs and excerpts, ideas
    list, and all claims — typically 1,200–1,800 chars per fixture case.

    After (B18): summary sentence + numbered claims with their source IDs —
    typically 150–350 chars.  The gate already validated sources before this
    function is called, so the agent only needs confirmed claim text and IDs.

    If research is a string it is returned unchanged (the agent wrote a summary
    string rather than a structured dict — treat it as already focused).
    """
    if research is None:
        return "No research was supplied. Do not invent evidence."
    if isinstance(research, str):
        return research.strip() or "No research was supplied. Do not invent evidence."

    summary = str(research.get("summary") or "").strip()
    claims = [
        item
        for item in list(research.get("claims") or [])
        if isinstance(item, Mapping) and item.get("text")
    ]

    lines: list[str] = []
    if summary:
        lines.append(f"Summary: {summary}")
    if claims:
        lines.append("Claims (cite the source_id when you use the claim):")
        for claim in claims:
            lines.append(
                f"  - {str(claim['text']).strip()} [source: {claim.get('source_id', '?')}]"
            )
    else:
        lines.append("No claims were provided. Do not invent evidence.")

    return "\n".join(lines) if lines else "No research was supplied. Do not invent evidence."


# ---------------------------------------------------------------------------
# Previous-draft truncation for revision briefs
# ---------------------------------------------------------------------------


def focused_previous(
    previous: Mapping[str, Any] | None,
    failed_fields: Sequence[str] | None = None,
) -> str | None:
    """Return a compact previous-draft string for a revision brief.

    ``previous`` is the full output dict from the last attempt.  On a revision,
    the agent only needs to know what the gate failed; every passing field can
    be described in one line so it stays stable.

    Returns ``None`` when ``previous`` is ``None`` (first attempt).

    Args:
        previous: the dict output from the last attempt.
        failed_fields: the field names the gate said to fix.  When ``None`` or
            empty, include all fields (safe fallback, same as before B18).
    """
    if previous is None:
        return None

    if not failed_fields:
        # Fallback: compact JSON (keep the original behaviour).
        raw = json.dumps(previous, ensure_ascii=False, sort_keys=True, default=str)
        return raw[:MAX_PREVIOUS_CHARS] + ("…" if len(raw) > MAX_PREVIOUS_CHARS else "")

    fields = list(failed_fields)
    # Always include status and reason so the agent sees the refusal context.
    for always in ("status", "reason"):
        if always not in fields:
            fields.append(always)

    kept = {k: v for k, v in previous.items() if k in fields}
    unchanged_keys = [k for k in previous if k not in fields]
    if unchanged_keys:
        kept["_unchanged_fields"] = unchanged_keys

    raw = json.dumps(kept, ensure_ascii=False, sort_keys=True, default=str)
    return raw[:MAX_PREVIOUS_CHARS] + ("…" if len(raw) > MAX_PREVIOUS_CHARS else "")


# ---------------------------------------------------------------------------
# Source-notes truncation
# ---------------------------------------------------------------------------


def truncate_source_notes(notes: str, *, max_chars: int = MAX_SOURCE_NOTES_CHARS) -> str:
    """Hard-cap untrusted source-note text before it enters the Analyst brief.

    Source notes come from research excerpts which may contain long passages of
    external text.  The Analyst only needs enough to identify the source; the
    actual excerpt never alters the arithmetic (the tools do that).
    """
    cleaned = str(notes or "").strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars] + f"\n[…truncated to {max_chars} chars]"


# ---------------------------------------------------------------------------
# Before/after report builder
# ---------------------------------------------------------------------------


def _safe_mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _safe_sum(values: list[float]) -> float | None:
    return round(sum(values), 4) if values else None


def build_b18_report(
    before_records: list[dict[str, Any]],
    after_records: list[dict[str, Any]],
    *,
    label: str = "fixture dev cases",
) -> dict[str, Any]:
    """Compare token counts and latency between two sets of JSONL log records.

    Both record lists should cover the same dev cases; the before list comes
    from the fixture self-test run before focused-research was applied, and the
    after list from a run after.

    The function never makes quality claims about agent output — the evaluator
    report from ``build_report`` carries those.  This report only tracks the
    efficiency metrics that B18 is responsible for.
    """

    def _stats(records: list[dict[str, Any]]) -> dict[str, Any]:
        call_records = [r for r in records if r.get("event", "call") == "call"]
        input_tokens = [r["input_tokens"] for r in call_records if r.get("input_tokens")]
        output_tokens = [r["output_tokens"] for r in call_records if r.get("output_tokens")]
        total_tokens = [r["total_tokens"] for r in call_records if r.get("total_tokens")]
        durations = [r["duration_ms"] for r in call_records if r.get("duration_ms")]
        costs = [r["cost_usd"] for r in call_records if r.get("cost_usd") is not None]
        errors = sum(1 for r in records if r.get("event") == "error")
        retries = sum(1 for r in records if r.get("event") == "retry")
        fallbacks = sum(1 for r in records if r.get("event") == "fallback")
        return {
            "calls": len(call_records),
            "total_input_tokens": int(sum(input_tokens)),
            "total_output_tokens": int(sum(output_tokens)),
            "total_tokens": int(sum(total_tokens)),
            "mean_input_tokens": _safe_mean(input_tokens),
            "mean_latency_ms": _safe_mean(durations),
            "total_cost_usd": _safe_sum(costs),
            "errors": errors,
            "retries": retries,
            "fallbacks": fallbacks,
        }

    bef = _stats(before_records)
    aft = _stats(after_records)

    def _delta(key: str) -> float | None:
        b, a = bef.get(key), aft.get(key)
        if b is None or a is None:
            return None
        return round(a - b, 2)

    def _pct(key: str) -> str:
        b, a = bef.get(key), aft.get(key)
        if not b:
            return "n/a"
        return f"{((a - b) / b) * 100:+.1f}%"

    table_rows = [
        ("Metric", "Before", "After", "Delta", "Change"),
        ("Total calls", bef["calls"], aft["calls"],
         _delta("calls"), _pct("calls")),
        ("Total input tokens", bef["total_input_tokens"], aft["total_input_tokens"],
         _delta("total_input_tokens"), _pct("total_input_tokens")),
        ("Total output tokens", bef["total_output_tokens"], aft["total_output_tokens"],
         _delta("total_output_tokens"), _pct("total_output_tokens")),
        ("Total tokens", bef["total_tokens"], aft["total_tokens"],
         _delta("total_tokens"), _pct("total_tokens")),
        ("Mean input tokens/call", bef["mean_input_tokens"], aft["mean_input_tokens"],
         _delta("mean_input_tokens"), _pct("mean_input_tokens")),
        ("Mean latency ms/call", bef["mean_latency_ms"], aft["mean_latency_ms"],
         _delta("mean_latency_ms"), _pct("mean_latency_ms")),
        ("Total cost USD", bef["total_cost_usd"], aft["total_cost_usd"],
         _delta("total_cost_usd"), _pct("total_cost_usd")),
        ("Errors", bef["errors"], aft["errors"], _delta("errors"), ""),
        ("Retries", bef["retries"], aft["retries"], _delta("retries"), ""),
        ("Fallbacks", bef["fallbacks"], aft["fallbacks"], _delta("fallbacks"), ""),
    ]

    return {
        "label": label,
        "before": bef,
        "after": aft,
        "table": table_rows,
        "note": (
            "Token counts come from the JsonlUsageLogger JSONL records; they are "
            "provider-reported and ``None`` when a model does not report them. "
            "Quality scores are in the separate evaluator report."
        ),
    }


def format_b18_report(report: dict[str, Any]) -> str:
    """Render the before/after table as plain text for the terminal and viva."""
    rows = report["table"]
    col_w = [max(len(str(row[i])) for row in rows) for i in range(5)]
    sep = "  ".join("-" * w for w in col_w)
    lines = [
        f"B18 context-engineering report — {report['label']}",
        "",
    ]
    for idx, row in enumerate(rows):
        line = "  ".join(str(row[i]).ljust(col_w[i]) for i in range(5))
        lines.append(line)
        if idx == 0:
            lines.append(sep)
    lines.extend(["", report["note"]])
    return "\n".join(lines)


__all__ = [
    "MAX_PREVIOUS_CHARS",
    "MAX_SOURCE_NOTES_CHARS",
    "briefing_tokens_estimate",
    "build_b18_report",
    "focused_previous",
    "focused_research",
    "format_b18_report",
    "truncate_source_notes",
]
