#!/usr/bin/env python
"""List free OpenRouter models that support tools and structured output.

Usage:
    python scripts/list_models.py
    python scripts/list_models.py --json

The OpenRouter models endpoint is public, so this script works before the API
key is filled in.  It only reads the catalogue; it never calls a model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Allow running directly from a fresh checkout without installing the package.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from contentos.model_catalog import (  # noqa: E402
    MODELS_URL,
    CatalogModel,
    select_free_models,
    select_vision_models,
)


def fetch_catalogue(
    url: str = MODELS_URL, *, timeout: float = 30.0, api_key: str | None = None
) -> list[dict[str, Any]]:
    """Fetch the raw model records from OpenRouter."""
    headers = {"Accept": "application/json", "User-Agent": "contentos-model-list/0.1"}
    key = api_key or os.getenv("OPENROUTER_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    data = payload.get("data")
    if not isinstance(data, list):
        msg = "Unexpected response from OpenRouter: missing a 'data' list"
        raise ValueError(msg)
    return data


def _format_table(models: list[CatalogModel]) -> str:
    rows = [
        ("MODEL ID", "CONTEXT", "STRUCTURED VIA"),
        ("-" * 48, "-" * 9, "-" * 18),
    ]
    for model in models:
        modes = []
        if "structured_outputs" in model.supported_parameters:
            modes.append("structured_outputs")
        elif "response_format" in model.supported_parameters:
            modes.append("response_format")
        rows.append((model.id, f"{model.context_length:,}", ", ".join(modes)))
    widths = [max(len(row[index]) for row in rows) for index in range(3)]
    return "\n".join(
        "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        for row in rows
    )


def _env_example(models: list[CatalogModel], vision: list[CatalogModel]) -> str:
    if not models:
        return "# No free model with tools + structured output was found."
    ordered = sorted(models, key=lambda item: item.context_length, reverse=True)
    strong = ordered[0].id
    judge = next((item.id for item in ordered if item.id != strong), strong)
    cheap = ordered[-1].id
    fallback = judge
    vision_id = vision[0].id if vision else "<no free vision model found>"
    return "\n".join(
        [
            "# Pick your own values; this is only a starting point.",
            f"MODEL_STRONG={strong}",
            f"MODEL_CHEAP={cheap}",
            f"MODEL_JUDGE={judge}",
            f"MODEL_FALLBACK={fallback}",
            f"MODEL_VISION={vision_id}",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--url", default=MODELS_URL, help="override the models endpoint")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    try:
        records = fetch_catalogue(args.url, timeout=args.timeout)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"Could not read the OpenRouter catalogue: {exc}", file=sys.stderr)
        return 1

    free = [record for record in records if str(record.get("id", "")).endswith(":free")]
    selected = select_free_models(records)
    vision = select_vision_models(records)

    if args.json:
        print(
            json.dumps(
                {
                    "total_models": len(records),
                    "free_models": len(free),
                    "selected": [model.to_dict() for model in selected],
                    "vision": [model.to_dict() for model in vision],
                },
                indent=2,
            )
        )
        return 0

    print(
        f"OpenRouter catalogue: {len(records)} models, {len(free)} free, "
        f"{len(selected)} free with tools + structured output"
    )
    print()
    if selected:
        print(_format_table(selected))
        print()
        print("Free vision-capable models among them:")
        if vision:
            for model in vision:
                print(f"  {model.id}")
        else:
            print("  none")
        print()
        print(_env_example(selected, vision))
    else:
        print("No free model matched all three requirements right now.")
    print()
    print(
        "Before relying on a free model, check its current limits on OpenRouter. "
        "Free models are commonly around 20 requests/minute and 50 requests/day."
    )
    print("Routers (openrouter/*) and floating aliases (~*) are excluded so runs are reproducible.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
