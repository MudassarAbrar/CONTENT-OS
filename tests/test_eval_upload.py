"""The upload/verify path, exercised against an in-memory fake client."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from contentos.evals.datasets import build_datasets

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "upload_eval_datasets.py"


def load_script():
    spec = importlib.util.spec_from_file_location("upload_eval_datasets", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FakeClient:
    def __init__(self) -> None:
        self.datasets: dict[str, dict] = {}

    def has_dataset(self, *, dataset_name: str) -> bool:
        return dataset_name in self.datasets

    def create_dataset(self, *, dataset_name: str, description: str = "") -> None:
        self.datasets[dataset_name] = {
            "description": description,
            "examples": [],
            "splits": set(),
        }

    def delete_dataset(self, *, dataset_name: str) -> None:
        self.datasets.pop(dataset_name)

    def create_examples(self, *, dataset_name: str, examples) -> None:
        for example in examples:
            self.datasets[dataset_name]["examples"].append(example)
            self.datasets[dataset_name]["splits"].add(example.split)

    def list_examples(self, *, dataset_name: str, splits=None):
        items = list(self.datasets[dataset_name]["examples"])
        if splits:
            return [item for item in items if item.split in set(splits)]
        return items

    def list_dataset_splits(self, *, dataset_name: str) -> list[str]:
        return sorted(self.datasets[dataset_name]["splits"])


@pytest.fixture()
def draft():
    return build_datasets()["content-os-researcher-eval"]


def test_upload_writes_examples_with_splits(draft) -> None:
    script = load_script()
    client = FakeClient()

    script.upload_one(client, draft, replace=False)

    stored = client.datasets[draft.name]
    assert len(stored["examples"]) == 24
    assert stored["splits"] == {"dev", "held-out"}
    assert stored["examples"][0].metadata["case_id"] == "R01"


def test_upload_refuses_to_overwrite_without_replace(draft) -> None:
    script = load_script()
    client = FakeClient()
    script.upload_one(client, draft, replace=False)

    with pytest.raises(SystemExit):
        script.upload_one(client, draft, replace=False)
    assert len(client.datasets[draft.name]["examples"]) == 24

    script.upload_one(client, draft, replace=True)
    assert len(client.datasets[draft.name]["examples"]) == 24


def test_verify_reads_the_counts_back(draft) -> None:
    script = load_script()
    client = FakeClient()
    script.upload_one(client, draft, replace=False)

    result = script.verify_one(client, draft)
    assert result["total"] == 24
    assert result["dev"] == 18
    assert result["held_out"] == 6
    assert result["problems"] == []


def test_verify_reports_a_missing_example(draft) -> None:
    script = load_script()
    client = FakeClient()
    script.upload_one(client, draft, replace=False)
    client.datasets[draft.name]["examples"].pop()

    result = script.verify_one(client, draft)
    assert result["total"] == 23
    assert any("expected 24 examples" in problem for problem in result["problems"])
