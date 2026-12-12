"""Run the fixture self-test and print the required evaluation report.

This is not a claim about agent quality.  It proves that the code checks and the
gate accept known-good candidates, reject known-bad candidates, and produce all
the required metrics with sample counts.
"""

from __future__ import annotations

import argparse
import json
import sys

from contentos.evals.report import build_report, format_report
from contentos.evals.selftest import run_fixture_suite


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the raw report dictionary instead of the table",
    )
    parser.add_argument(
        "--allow-failures",
        action="store_true",
        help="exit 0 even when a target or a fixture check fails",
    )
    args = parser.parse_args(argv)

    suite = run_fixture_suite()
    report = build_report(suite.records, label="fixture self-test (not agent output)")
    detection = suite.known_bad_detection

    if args.json:
        print(
            json.dumps(
                {
                    "report": report,
                    "known_bad": {
                        "total": suite.known_bad_total,
                        "rejected": suite.known_bad_rejected,
                        "detection": detection,
                    },
                    "known_good_failures": suite.judge_errors,
                    "missed_bad": suite.bad_failures,
                },
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )
    else:
        print(format_report(report))
        print()
        print(
            f"Known-bad fixtures rejected: {suite.known_bad_rejected}/"
            f"{suite.known_bad_total} ({detection:.1%})"
            if detection is not None
            else "Known-bad fixtures: none"
        )
        if suite.judge_errors:
            print("\nKNOWN-GOOD FAILURES:")
            for failure in suite.judge_errors[:20]:
                print(f"  - {failure}")
        if suite.bad_failures:
            print("\nKNOWN-BAD CANDIDATES THAT PASSED:")
            for failure in suite.bad_failures[:20]:
                print(f"  - {failure}")

    failed = False
    for agent in report["agents"].values():
        if not agent["task_success"].passed:
            failed = True
    for key in ("end_to_end",):
        if not report[key]["task_success"].passed:
            failed = True
    for platform in report["platforms"].values():
        if not platform["success"].passed:
            failed = True
    if not report["tool_success"].passed:
        failed = True
    if not report["negative_case_handling"].passed:
        failed = True
    if not report["prohibited_violations"]["passed"]:
        failed = True
    if suite.known_bad_rejected != suite.known_bad_total:
        failed = True
    if suite.judge_errors:
        failed = True

    if failed and not args.allow_failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
