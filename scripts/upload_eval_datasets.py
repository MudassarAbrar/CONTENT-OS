"""Upload the reviewed CONTENT OS datasets to LangSmith.

Prerequisites:
    1. Run ``python scripts/build_eval_datasets.py`` and review the JSON.
    2. Put a real key in ``LANGSMITH_API_KEY`` (and optionally
       ``LANGSMITH_ENDPOINT``) in ``.env``.

This script refuses to run without a key and refuses to overwrite an existing
dataset unless ``--replace`` is passed.  After uploading it reads the datasets
back and checks the totals and the dev/held-out split counts, so "it is visible
in LangSmith" is verified rather than assumed.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from contentos.evals.datasets import (
    DATASET_ROOT,
    DatasetDraft,
    build_datasets,
    load_datasets,
    validate_datasets,
)
from contentos.evals.fixtures import load_fixtures


def _client():
    from langsmith import Client

    from contentos.llm import get_model  # noqa: F401  (loads .env)
    from contentos.settings import env_str

    key = env_str("LANGSMITH_API_KEY")
    if not key:
        raise SystemExit(
            "LANGSMITH_API_KEY is empty.  Add a real LangSmith key to .env, then "
            "re-run this script.  Nothing was uploaded."
        )
    return Client(api_key=key)


def _as_example_create(example: dict[str, Any]):
    from langsmith.schemas import ExampleCreate

    return ExampleCreate(
        inputs=example["inputs"],
        reference_outputs=example["outputs"],
        metadata=example["metadata"],
        split=example["metadata"]["split"],
    )


def upload_one(client, draft: DatasetDraft, *, replace: bool) -> None:
    name = draft.name
    if client.has_dataset(dataset_name=name):
        if not replace:
            raise SystemExit(
                f"{name} already exists.  Re-run with --replace to delete and "
                "re-upload it.  Nothing was changed."
            )
        client.delete_dataset(dataset_name=name)

    client.create_dataset(dataset_name=name, description=draft.description)
    client.create_examples(
        dataset_name=name,
        examples=[_as_example_create(example) for example in draft.examples],
    )


def verify_one(client, draft: DatasetDraft) -> dict[str, Any]:
    name = draft.name
    total = len(list(client.list_examples(dataset_name=name)))
    counts: dict[str, int] = {}
    for split in ("dev", "held-out"):
        counts[split] = len(
            list(client.list_examples(dataset_name=name, splits=[split]))
        )
    splits = set(client.list_dataset_splits(dataset_name=name))
    problems: list[str] = []
    if total != len(draft.examples):
        problems.append(f"expected {len(draft.examples)} examples, found {total}")
    expected = draft.counts()
    if counts.get("dev") != expected["dev"]:
        problems.append(f"dev {counts.get('dev')}, expected {expected['dev']}")
    if counts.get("held-out") != expected["held_out"]:
        problems.append(
            f"held-out {counts.get('held-out')}, expected {expected['held_out']}"
        )
    if splits != {"dev", "held-out"}:
        problems.append(f"dataset splits are {sorted(splits)}")
    return {
        "dataset": name,
        "total": total,
        "dev": counts.get("dev"),
        "held_out": counts.get("held-out"),
        "problems": problems,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="delete an existing dataset of the same name before uploading",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate and print the plan without contacting LangSmith",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="skip the upload and only re-check what is already visible",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        drafts = build_datasets()
        validate_datasets(drafts)
        fixtures = load_fixtures()
        print("Dry run: no network calls.")
        for name, draft in drafts.items():
            counts = draft.counts()
            print(
                f"  {name:40} {counts['total']:>3} examples "
                f"({counts['dev']} dev / {counts['held_out']} held-out)"
            )
        print(
            f"  fixtures: {len(fixtures['research'])} research, "
            f"{len(fixtures['rag'])} RAG, "
            f"{len(fixtures['approvals'])} approvals, "
            f"{len(fixtures['adapters'])} adapters"
        )
        return 0

    drafts = load_datasets(DATASET_ROOT)
    validate_datasets(drafts)
    if len(drafts) != 8:
        raise SystemExit(f"expected 8 dataset drafts, found {len(drafts)}")

    client = _client()
    if not args.verify_only:
        for draft in drafts.values():
            upload_one(client, draft, replace=args.replace)

    failures = 0
    print(f"{'dataset':40} {'total':>5} {'dev':>4} {'held':>5} result")
    for draft in drafts.values():
        result = verify_one(client, draft)
        ok = not result["problems"]
        failures += 0 if ok else 1
        print(
            f"{result['dataset']:40} {result['total']:>5} "
            f"{result['dev']:>4} {result['held_out']:>5} "
            f"{'OK' if ok else 'MISMATCH'}"
        )
        for problem in result["problems"]:
            print(f"  - {problem}")

    if failures:
        print(f"\n{failures} dataset(s) did not match the local draft.", file=sys.stderr)
        return 1
    print("\nAll eight datasets are visible in LangSmith with the expected splits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
