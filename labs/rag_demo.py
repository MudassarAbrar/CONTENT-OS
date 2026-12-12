"""Offline proof of brand-book RAG, CRAG, Self-RAG and agentic retrieval.

Run with::

    python -W ignore labs/rag_demo.py

The demo creates a temporary brand book containing one CTA rule and one palette
rule.  It then shows:

1. the same model answering without retrieval (generic CTA) and with retrieval
   (the lowercase CTA from the brand book),
2. the four-strategy comparison and the recorded chosen strategy,
3. an unanswerable question reported as ``MISSING`` instead of invented.

No network call is made.  ``HashEmbeddings`` stands in for the configured
embedding model and every model call is scripted.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from contentos.evals.judges import RAG_CRITERIA
from contentos.evals.rag import scripted_rag_judge
from contentos.memory.embeddings import HashEmbeddings
from contentos.rag.compare import compare_strategies, record_strategy_choice
from contentos.rag.core import call_model
from contentos.rag.crag import crag_answer
from contentos.rag.index import IndexRegistry, build_user_index, configure_index_registry
from contentos.rag.naive import naive_answer
from contentos.rag.prompts import render_rag_prompt
from contentos.tools.allowlists import tools_for_agent

BRAND_BOOK = """\
CTA rule: write 'book a demo' in lowercase, never 'Book a Demo'.
Primary colour is #0B3D5C. Accent colour is #F2C142.
Tone: plain, direct and never use exclamation marks.
"""


class DemoModel:
    """A deterministic stand-in for the grader, answerer and planner."""

    def __call__(self, prompt: str) -> str:
        if "Chunk:" in prompt:
            if "home address" in prompt.casefold():
                return '{"grade": "no", "reason": "not a brand-book fact"}'
            return '{"grade": "yes", "reason": "the chunk states the rule"}'
        if "Answer the one check requested" in prompt:
            return '{"decision": true, "evidence": "supported by the chunk", "missing": ""}'
        if '"queries"' in prompt:
            return '{"queries": ["CTA rule", "lowercase CTA"], "needs_brand_book": true}'
        if "Rewrite it once" in prompt:
            return "brand CTA wording"
        if "Use ONLY the supplied brand-book context" in prompt:
            if "book a demo" in prompt.casefold():
                return "Use the lowercase CTA: book a demo."
            return "MISSING: the brand book does not state the CEO's home address."
        if "Answer directly" in prompt:
            return "Use 'Book a Demo' as the CTA."
        return '{"decision": true, "evidence": "", "missing": ""}'


def main() -> int:
    model = DemoModel()
    with tempfile.TemporaryDirectory() as raw:
        folder = Path(raw)
        brand_path = folder / "brand-book.md"
        brand_path.write_text(BRAND_BOOK, encoding="utf-8")

        registry = IndexRegistry(embeddings=HashEmbeddings(128))
        ingest = build_user_index(
            "demo-creator",
            [brand_path],
            embeddings=HashEmbeddings(128),
            registry=registry,
        )
        assert ingest.index is not None
        configure_index_registry(registry)

        print("== 1. Ingest ==")
        print(json.dumps(ingest.as_dict(), indent=2))

        question = "How should the CTA be written?"
        without = call_model(
            model, render_rag_prompt("direct-answer", question=question)
        )
        with_rag = naive_answer(question, ingest.index, model)
        print("\n== 2. The brand rule changes the output ==")
        print(f"question          : {question}")
        print(f"without brand book: {without}")
        print(f"with brand book   : {with_rag.answer}")
        print(f"retrieved sources : {[c.source for c in with_rag.contexts]}")
        changed = without != with_rag.answer and "book a demo" in with_rag.answer
        print(f"rule applied      : {changed}")

        print("\n== 3. Four-strategy comparison ==")
        judges = {
            criterion: scripted_rag_judge()
            for criterion in RAG_CRITERIA
        }
        comparison = compare_strategies(
            question,
            ingest.index,
            model,
            reference="book a demo",
            judges=judges,
        )
        for name, item in comparison["results"].items():
            print(
                f"{name:9s} passed={item['passed']!s:5s} "
                f"criteria={item['criteria_passed']}/4 score={item['total_score']}/20"
            )
        print(f"chosen strategy   : {comparison['chosen']}")
        print(f"rationale         : {comparison['rationale']}")
        print(f"hosted alternative: {comparison['hosted_alternative']}")
        record = record_strategy_choice(comparison)
        print(f"recorded at       : {record.relative_to(Path.cwd())}")

        print("\n== 4. An unanswerable question is reported missing ==")
        missing = crag_answer(
            "What is the CEO's home address?",
            ingest.index,
            model,
            max_rewrites=1,
            allow_web_search=True,
        )
        print(f"missing flag      : {missing.missing}")
        print(f"answer            : {missing.answer}")
        print(f"trace steps       : {[step['step'] for step in missing.steps]}")

        print("\n== 5. Tool exposure ==")
        print(
            "manager tools:",
            [tool.name for tool in tools_for_agent("manager")],
        )
        print(
            "publisher tools:",
            [tool.name for tool in tools_for_agent("publisher")],
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
