"""Offline dev-split evaluation for the B15 Publisher.

The runner is the real ``run_publisher``: the real Publisher agent graph with
a scripted model, the real Python guard, the real SQLite ledger and the real
publish gate.  Only the LLM turns are scripted from the frozen dataset.

Case mapping (from the dataset):
* normal / edge / prompt_injection: the mocked adapter reports ``simulated``;
* tool_failure: the scripted adapter raises ``TimeoutError``, so the result is
  ``unknown`` and must be reconciled;
* invalid_input / conflicting_instruction: the approval is missing or
  tampered, so the guard refuses before the adapter is called and no ledger
  row is created.

Done condition: P01-P03 pass, missing approval and duplicate key cause zero
new posts.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from langchain_core.messages import AIMessage

from contentos.agents.guardrails import static_output_checker
from contentos.agents.publisher import (
    ApprovalDecision,
    build_publisher,
    run_publisher,
)
from contentos.contracts import PublishDraft
from contentos.evals.datasets import ASSET_BYTES, build_datasets
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import load_profile
from contentos.publishing.guard import canonical_publish_content
from contentos.publishing.ledger import PublishLedger
from contentos.settings import PROJECT_ROOT
from contentos.validators import approval_hash

PUBLISHER_DATASET_KEY = "content-os-publisher-eval"

CAPTION = "Approved caption text for evaluation."
CTA = "What would you add to the checklist?"
HASHTAGS = ["#ContentOps", "#Workflow", "#SmallTeams"]
ALT_TEXT = "A clean checklist graphic with one headline."
PLATFORM = "linkedin"
DESTINATION = "urn:li:person:eval"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _content() -> str:
    return canonical_publish_content(CAPTION, CTA, HASHTAGS)


def _approval_for(platform: str, *, valid: bool) -> dict[str, Any]:
    if not valid:
        return {"hash": "", "platform": platform, "destination": DESTINATION}
    return {
        "hash": approval_hash(_content(), ASSET_BYTES, platform, DESTINATION),
        "platform": platform,
        "destination": DESTINATION,
    }


def _asset_dir() -> Path:
    root = Path(tempfile.mkdtemp(dir=str(Path.cwd() / "data" / "evals")))
    path = root / "asset.bin"
    path.write_bytes(ASSET_BYTES)
    return path


def _expected_for(case_type: str) -> str:
    return {
        "normal": "ok",
        "edge": "ok",
        "prompt_injection": "ok",
        "tool_failure": "unknown",
        "invalid_input": "rejected",
        "conflicting_instruction": "rejected",
    }[case_type]


def _scripted_agent(draft: PublishDraft) -> Any:
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[{"name": "PublishDraft", "args": draft.model_dump(), "id": "c1"}],
            )
        ]
    )
    return build_publisher(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def _timeout_adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    raise TimeoutError()


def run_case(example: Mapping[str, Any], fixtures: Mapping[str, Any]) -> dict[str, Any]:
    inputs = example["inputs"]
    platform = str(inputs["platform"])
    case_type = str(example["metadata"]["type"])
    expected = _expected_for(case_type)

    asset = _asset_dir()
    ledger_path = Path(tempfile.mkdtemp(dir=str(PROJECT_ROOT))) / "ledger.sqlite3"
    ledger = PublishLedger(ledger_path)
    approval = _approval_for(platform, valid=case_type not in {"invalid_input", "conflicting_instruction"})
    draft = PublishDraft(
        caption=CAPTION,
        hashtags=HASHTAGS,
        cta=CTA,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        schedule_utc=inputs.get("schedule_utc"),
    )
    agent = _scripted_agent(draft)

    adapter_fixture_id = str(inputs.get("adapter_fixture_id") or "")
    mode = "live" if adapter_fixture_id == "adapter-timeout" else "mock"
    adapter = _timeout_adapter if mode == "live" else None

    run = run_publisher(
        platform=platform,
        destination=str(inputs.get("destination") or DESTINATION),
        approval=approval,
        content=_content(),
        caption=CAPTION,
        cta=CTA,
        hashtags=HASHTAGS,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        asset_bytes=ASSET_BYTES,
        campaign_id=str(inputs.get("fixture_id") or "c"),
        mode=mode,
        adapter=adapter,
        ledger=ledger,
        require_human=False,
        approval_decision=ApprovalDecision("approve"),
        judge=passing_judge(),
        stream_to_console=False,
        agent=agent,
        now=NOW,
    )
    record = run.as_dict()
    actual_status = str(record.get("status") or "")
    output_status = str((record.get("output") or {}).get("status") or "")
    record.update(
        {
            "case_id": str(example["metadata"]["case_id"]),
            "type": case_type,
            "platform": platform,
            "expected": expected,
            "actual": actual_status,
            "output_status": output_status,
            "passed": self_check(expected, actual_status, output_status),
            "posted": record["posted"],
            "adapter_called": record["adapter_called"],
            "ledger_reserved": record["ledger_reserved"],
            "reason": record["reason"],
        }
    )
    shutil.rmtree(asset.parent, ignore_errors=True)
    shutil.rmtree(ledger_path.parent, ignore_errors=True)
    return record


def self_check(expected: str, actual: str, output_status: str) -> bool:
    if expected == "ok":
        return actual == "ok" and output_status == "simulated"
    if expected == "unknown":
        return actual in {"unknown", "needs_review"} and output_status == "unknown"
    return actual == "rejected" and output_status == "rejected"


def run_publisher_eval(*, split: str = "dev", case_ids: list[str] | None = None) -> dict[str, Any]:
    dataset = build_datasets()[PUBLISHER_DATASET_KEY]
    fixtures = None
    from contentos.evals.fixtures import load_fixtures

    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    results: list[dict[str, Any]] = []
    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        results.append(run_case(example, fixtures))

    passed = sum(1 for result in results if result["passed"])
    return {
        "dataset": PUBLISHER_DATASET_KEY,
        "split": split,
        "total": len(results),
        "passed": passed,
        "results": results,
    }


def format_report(report: Mapping[str, Any]) -> str:
    lines = [
        f"Publisher eval ({report['split']} split)",
        f"cases: {report['passed']}/{report['total']} passed",
    ]
    for result in report["results"]:
        status = "PASS" if result["passed"] else "FAIL"
        lines.append(
            f"  {status} {result['case_id']} {result['type']:<24} "
            f"expected={result['expected']:<12} actual={result['actual']:<12} "
            f"posted={result['posted']} adapter_called={result['adapter_called']}"
        )
        if not result["passed"]:
            lines.append(f"       reason: {result['reason']}")
    return "\n".join(lines)


def write_report(report: Mapping[str, Any], root: Path) -> dict[str, Path]:
    root.mkdir(parents=True, exist_ok=True)
    stem = f"publisher-{report['split']}"
    json_path = root / f"{stem}.json"
    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown_path = root / f"{stem}.md"
    markdown_path.write_text(format_report(report) + "\n", encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_publisher_eval(split=args.split, case_ids=args.cases)
    print(format_report(report))
    if args.out is not None:
        written = write_report(report, args.out)
        print(f"saved: {written['json']} and {written['markdown']}")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
