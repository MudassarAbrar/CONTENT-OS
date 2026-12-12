"""Offline tests for B09 brand-book RAG.

Every model is a scripted callable and every embedding is ``HashEmbeddings``.
No provider is contacted, and no test depends on a developer's ``.env``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import pytest

from contentos.context import AgentContext
from contentos.evals.judges import RAG_CRITERIA
from contentos.evals.rag import scripted_rag_judge
from contentos.memory.embeddings import HashEmbeddings
from contentos.rag.agentic import agentic_answer, plan_retrieval
from contentos.rag.compare import compare_strategies, record_strategy_choice
from contentos.rag.core import RetrievedChunk
from contentos.rag.crag import crag_answer
from contentos.rag.errors import LoaderError, RagDependencyError
from contentos.rag.index import (
    IndexRegistry,
    build_user_index,
    configure_index_registry,
    reset_index_registry,
)
from contentos.rag.loaders import (
    load_brand_files,
    load_document,
    load_docx,
    load_pdf,
)
from contentos.rag.naive import naive_answer
from contentos.rag.prompts import load_rag_prompts
from contentos.rag.self_rag import self_rag_answer
from contentos.rag.splitter import split_documents
from contentos.rag.tool import RAG_ALLOWED_ROLES, rag_tool
from contentos.tools.allowlists import AGENT_TOOL_NAMES, MODEL_TOOLS, tools_for_agent
from contentos.tools.output_checks import check_registry_complete, check_tool_output

BRAND_TEXT = (
    "CTA rule: write 'book a demo' in lowercase, never 'Book a Demo'.\n"
    "Primary colour is #0B3D5C. Accent colour is #F2C142.\n"
    "Never use exclamation marks.\n"
)


class QueueModel:
    """A callable that returns queued replies and records every prompt."""

    def __init__(self, replies: Sequence[str]) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.replies:
            raise AssertionError(f"unexpected model call: {prompt[:120]!r}")
        return self.replies.pop(0)


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_index_registry()
    yield
    reset_index_registry()


def make_index(tmp_path: Path, text: str = BRAND_TEXT, user: str = "alice"):
    path = tmp_path / f"{user}-brand.md"
    path.write_text(text, encoding="utf-8")
    registry = IndexRegistry(embeddings=HashEmbeddings(128))
    result = build_user_index(
        user,
        [path],
        embeddings=HashEmbeddings(128),
        registry=registry,
    )
    assert result.index is not None
    return result.index, registry


def test_rag_prompt_blocks_are_loaded() -> None:
    prompts = load_rag_prompts()
    assert set(prompts) >= {
        "answer",
        "direct-answer",
        "brand-image-describer",
        "crag-grader",
        "query-rewriter",
        "self-check",
        "agentic-plan",
    }


def test_text_pdf_and_docx_loaders(tmp_path: Path) -> None:
    text_path = tmp_path / "brand.txt"
    text_path.write_text(BRAND_TEXT, encoding="utf-8")
    assert "book a demo" in load_document(text_path)[0].page_content

    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    pdf_path = tmp_path / "brand.pdf"
    canvas = reportlab.Canvas(str(pdf_path))
    canvas.drawString(72, 720, "Brand CTA: book a demo")
    canvas.showPage()
    canvas.drawString(72, 720, "Accent colour: #F2C142")
    canvas.showPage()
    canvas.save()
    pages = load_pdf(pdf_path)
    assert [page.metadata["page"] for page in pages] == [1, 2]
    assert "book a demo" in pages[0].page_content

    docx = pytest.importorskip("docx")
    docx_path = tmp_path / "brand.docx"
    document = docx.Document()
    document.add_paragraph("Brand voice: plain and direct.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Accent"
    table.cell(0, 1).text = "#F2C142"
    document.save(docx_path)
    loaded = load_docx(docx_path)[0]
    assert "plain and direct" in loaded.page_content
    assert "Accent | #F2C142" in loaded.page_content


def test_image_loader_uses_vision_and_falls_back_cleanly(tmp_path: Path) -> None:
    pytest.importorskip("PIL.Image")
    from PIL import Image

    image_path = tmp_path / "palette.png"
    Image.new("RGB", (24, 16), (11, 61, 92)).save(image_path)

    seen: list[str] = []

    def vision(prompt: str, path: Path) -> str:
        seen.append(prompt)
        assert path == image_path
        return "Palette: #0b3d5c. Layout: left aligned. Type: geometric sans."

    document = load_document(image_path, vision=vision)[0]
    assert document.metadata["kind"] == "image"
    assert document.metadata["vision"] is True
    assert "left aligned" in document.page_content
    assert "palette" in seen[0].casefold()

    fallback = load_document(image_path)[0]
    assert fallback.metadata["vision"] is False
    assert "Dominant palette" in fallback.page_content


def test_unsupported_and_missing_files_are_skipped(tmp_path: Path) -> None:
    bad = tmp_path / "brand.exe"
    bad.write_bytes(b"not a brand book")
    report = load_brand_files([bad, tmp_path / "absent.md"])
    assert report.skipped
    assert report.errors
    assert all(error["code"] == "LoaderError" for error in report.errors)

    result = build_user_index(
        "alice", [], embeddings=HashEmbeddings(64), registry=IndexRegistry()
    )
    assert result.skipped
    assert "not uploaded" in result.skipped_reason

    with pytest.raises(RagDependencyError, match="Docling"):
        dummy = tmp_path / "dummy.pdf"
        dummy.write_bytes(b"%PDF-1.4\n")
        load_document(dummy, use_docling=True)


def test_splitter_uses_1000_200_and_adds_chunk_index() -> None:
    from langchain_core.documents import Document

    long_text = ("A brand rule sentence. " * 200).strip()
    chunks = split_documents(
        [Document(page_content=long_text, metadata={"source": "brand.md"})]
    )
    assert len(chunks) > 1
    assert all(len(chunk.page_content) <= 1000 for chunk in chunks)
    assert [chunk.metadata["chunk"] for chunk in chunks] == list(range(len(chunks)))
    with pytest.raises(ValueError, match="chunk_overlap"):
        split_documents(
            [Document(page_content="x", metadata={})],
            chunk_size=100,
            chunk_overlap=100,
        )


def test_per_user_isolation(tmp_path: Path) -> None:
    registry = IndexRegistry(embeddings=HashEmbeddings(128))
    alice_path = tmp_path / "alice.md"
    bob_path = tmp_path / "bob.md"
    alice_path.write_text("Alice brand colour is teal.", encoding="utf-8")
    bob_path.write_text("Bob brand colour is orange.", encoding="utf-8")
    build_user_index(
        "alice", [alice_path], embeddings=HashEmbeddings(128), registry=registry
    )
    build_user_index(
        "bob", [bob_path], embeddings=HashEmbeddings(128), registry=registry
    )

    alice = registry.require("alice")
    bob = registry.require("bob")
    alice_hits = alice.search("brand colour", k=4)
    bob_hits = bob.search("brand colour", k=4)
    assert alice_hits and all("Alice" in doc.page_content for doc, _ in alice_hits)
    assert bob_hits and all("Bob" in doc.page_content for doc, _ in bob_hits)
    assert all(
        doc.metadata["user_id"] == "alice" for doc, _ in alice_hits
    )


def test_naive_rag_applies_a_brand_rule_and_reports_empty_context(
    tmp_path: Path,
) -> None:
    index, _ = make_index(tmp_path)
    model = QueueModel(["Use the lowercase CTA: book a demo."])
    result = naive_answer("How should the CTA be written?", index, model)

    assert not result.missing
    assert "book a demo" in result.answer
    assert "book a demo" in model.prompts[0]
    assert result.strategy == "naive"
    assert result.contexts

    empty = IndexRegistry(embeddings=HashEmbeddings(64)).register("empty", [])
    untouched = QueueModel([])
    missing = naive_answer("How should the CTA be written?", empty, untouched)
    assert missing.missing
    assert missing.answer.startswith("MISSING:")
    assert untouched.prompts == []


def test_crag_grades_and_rewrites_once(tmp_path: Path) -> None:
    index, _ = make_index(tmp_path)
    model = QueueModel(
        [
            '{"grade": "no", "reason": "only the palette"}',
            "brand call to action wording",
            '{"grade": "yes", "reason": "states the CTA rule"}',
            "book a demo",
        ]
    )
    result = crag_answer("How should the CTA be written?", index, model)
    assert not result.missing
    assert result.answer == "book a demo"
    assert result.rewritten_query == "brand call to action wording"
    assert any(step["step"] == "rewrite" for step in result.steps)


def test_crag_reports_missing_and_does_not_web_search_a_private_question(
    tmp_path: Path,
) -> None:
    index, _ = make_index(tmp_path)
    web_calls: list[str] = []

    def web(question: str) -> list[dict[str, str]]:
        web_calls.append(question)
        return [{"url": "https://example.com", "snippet": "unused"}]

    model = QueueModel(
        [
            '{"grade": "no", "reason": "no address"}',
            "rewritten query",
            '{"grade": "no", "reason": "still no address"}',
        ]
    )
    result = crag_answer(
        "What is the CEO's home address?",
        index,
        model,
        web_search=web,
        allow_web_search=True,
    )
    assert result.missing
    assert result.answer.startswith("MISSING:")
    assert "ask the creator" in result.answer.casefold()
    assert web_calls == []
    assert any(step["step"] == "creator_fallback" for step in result.steps)


def test_crag_web_search_is_allowed_for_a_public_fact(tmp_path: Path) -> None:
    index, _ = make_index(tmp_path)
    web_calls: list[str] = []

    def web(question: str) -> list[dict[str, str]]:
        web_calls.append(question)
        return [
            {
                "title": "Capital",
                "url": "https://example.com/paris",
                "snippet": "Paris is the capital of France.",
            }
        ]

    model = QueueModel(
        [
            '{"grade": "no", "reason": "not a brand fact"}',
            "Paris is the capital of France.",
        ]
    )
    result = crag_answer(
        "What is the capital of France?",
        index,
        model,
        max_rewrites=0,
        web_search=web,
        allow_web_search=True,
    )
    assert not result.missing
    assert result.strategy == "crag+web"
    assert web_calls == ["What is the capital of France?"]
    assert result.contexts[0].kind == "web"


def test_self_rag_happy_path_and_retrieve_skip(tmp_path: Path) -> None:
    index, _ = make_index(tmp_path)
    happy = QueueModel(
        [
            '{"decision": true, "evidence": "needs the rule", "missing": ""}',
            '{"decision": true, "evidence": "the chunk is relevant", "missing": ""}',
            "book a demo",
            '{"decision": true, "evidence": "the draft quotes the rule", "missing": ""}',
            '{"decision": true, "evidence": "it answers the question", "missing": ""}',
        ]
    )
    result = self_rag_answer("How should the CTA be written?", index, happy)
    assert not result.missing
    assert result.answer == "book a demo"
    assert [step["check"] for step in result.steps if step["step"] == "self_check"] == [
        "retrieve",
        "relevant",
        "grounded",
        "useful",
    ]

    skip = QueueModel(
        [
            '{"decision": false, "evidence": "general advice", "missing": ""}',
            "Keep it short.",
        ]
    )
    direct = self_rag_answer("How do I write a short post?", index, skip)
    assert direct.answer == "Keep it short."
    assert any(step["step"] == "direct_answer" for step in direct.steps)


def test_self_rag_relevance_and_grounding_loops_are_bounded(tmp_path: Path) -> None:
    index, _ = make_index(tmp_path)
    irrelevant = QueueModel(
        [
            '{"decision": true, "evidence": "", "missing": ""}',
            '{"decision": false, "evidence": "palette only", "missing": "no CTA rule"}',
            "rewritten CTA query",
            '{"decision": false, "evidence": "still palette", "missing": "no CTA rule"}',
        ]
    )
    result = self_rag_answer(
        "How should the CTA be written?", index, irrelevant, max_loops=1
    )
    assert result.missing
    assert "no CTA rule" in result.answer
    assert sum(1 for step in result.steps if step["step"] == "rewrite") == 1

    ungrounded = QueueModel(
        [
            '{"decision": true, "evidence": "", "missing": ""}',
            '{"decision": true, "evidence": "", "missing": ""}',
            "book a demo",
            '{"decision": false, "evidence": "not supported", "missing": "no support"}',
            "book a demo",
            '{"decision": false, "evidence": "still not supported", "missing": "no support"}',
        ]
    )
    result = self_rag_answer(
        "How should the CTA be written?", index, ungrounded, max_loops=1
    )
    assert result.missing
    assert sum(1 for step in result.steps if step["step"] == "revise") == 1


def test_agentic_plans_queries_and_dedupes(tmp_path: Path) -> None:
    index, _ = make_index(tmp_path)
    model = QueueModel(
        [
            '{"queries": ["CTA rule", "lowercase CTA"], "needs_brand_book": true}',
            "book a demo",
        ]
    )
    result = agentic_answer("How should the CTA be written?", index, model)
    assert not result.missing
    assert result.answer == "book a demo"
    assert result.strategy == "agentic"
    assert len(result.contexts) == 1
    plan = next(step for step in result.steps if step["step"] == "plan")
    assert plan["queries"] == ["CTA rule", "lowercase CTA"]

    queries, needs = plan_retrieval(
        QueueModel(['{"queries": ["x"], "needs_brand_book": false}']),
        "question",
    )
    assert queries == ["x"]
    assert needs is False


def test_rag_tool_is_allowlisted_only_for_four_roles() -> None:
    assert set(RAG_ALLOWED_ROLES) == {
        "manager",
        "hook-writer",
        "script-writer",
        "designer",
    }
    for role in RAG_ALLOWED_ROLES:
        assert "rag_tool" in {tool.name for tool in tools_for_agent(role)}
    for role in {"researcher", "analyst", "publisher"}:
        assert "rag_tool" not in {tool.name for tool in tools_for_agent(role)}
    assert {tool.name for tool in MODEL_TOOLS} == set(
        name for names in AGENT_TOOL_NAMES.values() for name in names
    )
    assert check_registry_complete([tool.name for tool in MODEL_TOOLS]) == []


def test_rag_tool_reads_runtime_context_and_checks_output(tmp_path: Path) -> None:
    index, registry = make_index(tmp_path)
    configure_index_registry(registry)
    runtime = _runtime("alice", "manager")
    payload = rag_tool.invoke(
        {"query": "CTA rule", "top_k": 2, "runtime": runtime}
    )
    assert payload["ok"] is True
    assert payload["data"]["count"] >= 1
    assert payload["data"]["passages"][0]["text"]
    checks = check_tool_output(
        "rag_tool", {"query": "CTA rule", "top_k": 2}, payload
    )
    assert all(check.passed for check in checks)

    wrong_user = rag_tool.invoke(
        {"query": "CTA rule", "runtime": _runtime("bob", "manager")}
    )
    assert wrong_user["ok"] is False
    assert wrong_user["error"]["code"] == "not_found"

    wrong_role = rag_tool.invoke(
        {"query": "CTA rule", "runtime": _runtime("alice", "publisher")}
    )
    assert wrong_role["ok"] is False
    assert wrong_role["error"]["code"] == "invalid_input"

    broken = {
        "ok": True,
        "data": {
            "query": "other",
            "count": 2,
            "missing": False,
            "passages": [{"text": "", "source": 1, "page": "x", "score": "high"}],
        },
    }
    assert not all(
        check.passed
        for check in check_tool_output("rag_tool", {"query": "CTA rule"}, broken)
    )


class RouterModel:
    """Answer every prompt the comparison strategies can send."""

    def __call__(self, prompt: str) -> str:
        if "Chunk:" in prompt:
            return '{"grade": "yes", "reason": "the chunk states the CTA rule"}'
        if "Answer the one check requested" in prompt:
            return '{"decision": true, "evidence": "supported", "missing": ""}'
        if '"queries"' in prompt:
            return '{"queries": ["CTA rule"], "needs_brand_book": true}'
        if "Use ONLY the supplied brand-book context" in prompt:
            return "book a demo"
        if "Answer directly" in prompt:
            return "book a demo"
        return '{"grade": "yes", "reason": "default"}'


def test_comparison_uses_four_evaluators_and_records_the_choice(
    tmp_path: Path,
) -> None:
    index, _ = make_index(tmp_path)
    judges = {
        criterion: scripted_rag_judge() for criterion in RAG_CRITERIA
    }
    comparison = compare_strategies(
        "How should the CTA be written?",
        index,
        RouterModel(),
        reference="book a demo",
        judges=judges,
    )
    assert set(comparison["results"]) == {"naive", "crag", "self-rag", "agentic"}
    for item in comparison["results"].values():
        assert set(item["criteria"]) == set(RAG_CRITERIA)
        assert item["total_score"] == 16
        assert item["passed"] is True
    assert comparison["chosen"] in comparison["results"]

    record = record_strategy_choice(comparison, tmp_path / "choice.json")
    saved = json.loads(record.read_text(encoding="utf-8"))
    assert saved["chosen"] == comparison["chosen"]
    assert set(saved["results"]) == set(comparison["results"])
    assert saved["hosted_alternative"]


def _runtime(user_id: str, role: str):
    from langchain.tools import ToolRuntime

    return ToolRuntime(
        state={},
        context=AgentContext(user_id=user_id, role=role),
        config={},
        stream_writer=lambda _: None,
        tool_call_id="call-1",
        store=None,
    )
