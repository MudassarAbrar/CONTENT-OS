"""Build the eight CONTENT OS datasets and write reviewable local JSON.

Run this first.  It writes:

    data/datasets/content-os-*-eval.json   (eight drafts)
    data/datasets/manifest.json            (counts)
    data/datasets/fixtures/*.json          (frozen research, adapters, RAG)
    data/datasets/fixtures/assets/*.jpg    (exact-size Designer images)

Nothing is uploaded.  Review the diffs, then run ``scripts/upload_eval_datasets.py``.
"""

from __future__ import annotations

import sys

from contentos.evals.datasets import (
    DATASET_ROOT,
    build_datasets,
    validate_datasets,
    write_datasets,
)


def main() -> int:
    datasets = build_datasets()
    try:
        validate_datasets(datasets)
    except Exception as exc:
        print(f"DATASET ERROR: {exc}", file=sys.stderr)
        return 1

    written = write_datasets(DATASET_ROOT)

    total = 0
    print("CONTENT OS evaluation datasets")
    print(f"{'dataset':40} {'total':>5} {'dev':>4} {'held':>5} {'LI':>3} {'IG':>3}")
    for name, draft in datasets.items():
        counts = draft.counts()
        total += counts["total"]
        print(
            f"{name:40} {counts['total']:>5} {counts['dev']:>4} "
            f"{counts['held_out']:>5} {counts['linkedin']:>3} {counts['instagram']:>3}"
        )
    print(f"{'TOTAL':40} {total:>5}")
    print()
    print(f"Wrote {len(written)} dataset drafts and fixtures under {DATASET_ROOT}")
    print("Review the JSON, then run: python scripts/upload_eval_datasets.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
