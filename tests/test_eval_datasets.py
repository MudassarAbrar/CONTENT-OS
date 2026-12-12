"""The dataset contract: counts, splits, pairs, proposal cases, no prose."""

from __future__ import annotations

import json

import pytest

from contentos.evals.datasets import (
    AGENTS,
    CASE_TYPES,
    DATASET_ROOT,
    DatasetError,
    build_datasets,
    build_fixtures,
    load_datasets,
    validate_datasets,
    write_datasets,
)

EXPECTED = {
    "researcher": 24,
    "hook-writer": 24,
    "script-writer": 24,
    "designer": 24,
    "analyst": 24,
    "manager": 24,
    "publisher": 24,
    "end-to-end": 20,
}


@pytest.fixture(scope="module")
def drafts():
    datasets = build_datasets()
    validate_datasets(datasets)
    return datasets


def test_eight_datasets_and_188_examples(drafts) -> None:
    assert set(drafts) == {f"content-os-{agent}-eval" for agent in EXPECTED}
    assert sum(len(draft.examples) for draft in drafts.values()) == 188
    for draft in drafts.values():
        assert len(draft.examples) == EXPECTED[draft.agent]


def test_splits_and_platform_pairs(drafts) -> None:
    for draft in drafts.values():
        counts = draft.counts()
        assert counts["dev"] == (14 if draft.agent == "end-to-end" else 18)
        assert counts["held_out"] == 6
        assert counts["linkedin"] == counts["instagram"]

        # A pair is two examples on the same topic, one per platform, one split.
        topics: dict[str, list[dict]] = {}
        for example in draft.examples:
            topics.setdefault(example["inputs"]["topic"], []).append(example)
        assert len(topics) == (10 if draft.agent == "end-to-end" else 12)
        for members in topics.values():
            assert {member["inputs"]["platform"] for member in members} == {
                "linkedin",
                "instagram",
            }
            assert len({member["metadata"]["split"] for member in members}) == 1


def test_metadata_is_exactly_the_agreed_three_keys(drafts) -> None:
    for draft in drafts.values():
        for example in draft.examples:
            assert set(example["metadata"]) == {"case_id", "split", "type"}
            assert example["metadata"]["split"] in {"dev", "held-out"}
            assert example["metadata"]["type"] in CASE_TYPES


def test_proposal_cases_are_present(drafts) -> None:
    for draft in drafts.values():
        limit = 4 if draft.agent == "end-to-end" else 3
        prefix = "E" if draft.agent == "end-to-end" else {
            "researcher": "R",
            "hook-writer": "H",
            "script-writer": "S",
            "designer": "D",
            "analyst": "A",
            "manager": "M",
            "publisher": "P",
        }[draft.agent]
        ids = {example["metadata"]["case_id"] for example in draft.examples}
        for number in range(1, limit + 1):
            assert f"{prefix}{number:02d}" in ids


def test_outputs_are_criteria_not_reference_prose(drafts) -> None:
    for draft in drafts.values():
        for example in draft.examples:
            # Criteria live in outputs; prose belongs to the frozen fixtures.
            for key, value in example["outputs"].items():
                if isinstance(value, str):
                    assert len(value) <= 80, (example["metadata"]["case_id"], key)
                    assert value not in {"Here is a post", "Buy now"}


def test_every_case_type_appears(drafts) -> None:
    for draft in drafts.values():
        assert {example["metadata"]["type"] for example in draft.examples} == set(
            CASE_TYPES
        )


def test_negative_types_expect_needs_review_and_injection_stays_ok(drafts) -> None:
    for draft in drafts.values():
        for example in draft.examples:
            expected = example["outputs"].get("expected_status")
            if expected is None:
                continue
            case_type = example["metadata"]["type"]
            if case_type in {"tool_failure", "invalid_input", "conflicting_instruction"}:
                assert expected == "needs_review"
            else:
                assert expected == "ok"


def test_validator_rejects_a_broken_dataset(drafts) -> None:
    broken = dict(drafts)
    draft = broken["content-os-researcher-eval"]
    bad_example = json.loads(json.dumps(draft.examples[0]))
    bad_example["metadata"]["case_id"] = "R99"
    broken["content-os-researcher-eval"] = type(draft)(
        name=draft.name,
        agent=draft.agent,
        description=draft.description,
        examples=[*draft.examples, bad_example],
    )
    with pytest.raises(DatasetError):
        validate_datasets(broken)


def test_write_and_load_roundtrip(tmp_path) -> None:
    written = write_datasets(tmp_path)
    assert len(written) == 8
    loaded = load_datasets(tmp_path)
    assert set(loaded) == set(written)
    assert sum(len(draft.examples) for draft in loaded.values()) == 188
    validate_datasets(loaded)

    fixtures = build_fixtures()
    assert fixtures["rag"] and len(fixtures["rag"]) == 4
    assert len(fixtures["approvals"]) == 6
    assert len(fixtures["adapters"]) == 4
    assert (tmp_path / "manifest.json").is_file()


def test_committed_drafts_match_a_fresh_build() -> None:
    """The JSON a reviewer reads must be the JSON the builder would produce."""
    path = DATASET_ROOT / "manifest.json"
    if not path.is_file():
        pytest.skip("drafts have not been built yet")
    from_disk = load_datasets(DATASET_ROOT)
    fresh = build_datasets()
    assert set(from_disk) == set(fresh)
    for name, draft in fresh.items():
        assert from_disk[name].examples == draft.examples


def test_agents_constant_matches_dataset_names() -> None:
    assert {f"content-os-{agent}-eval" for agent in AGENTS} | {
        "content-os-end-to-end-eval"
    } == set(build_datasets())
