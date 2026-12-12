"""Brand-book RAG: loading, per-user indexing, and four retrieval strategies.

The default path is local and inspectable: ``InMemoryVectorStore`` (or Chroma
when the optional extra is installed), ``RecursiveCharacterTextSplitter`` at
1000/200, and graded CRAG retrieval.  Agents reach it only through ``rag_tool``,
which is allowlisted to the Manager, Hook Writer, Script Writer and Designer.
"""

from contentos.rag.agentic import agentic_answer, agentic_search, plan_retrieval
from contentos.rag.compare import (
    DEFAULT_STRATEGY,
    HOSTED_ALTERNATIVE,
    compare_strategies,
    record_strategy_choice,
)
from contentos.rag.core import RagResult, RetrievedChunk
from contentos.rag.crag import crag_answer
from contentos.rag.errors import (
    LoaderError,
    RagDependencyError,
    RagError,
    VectorStoreError,
)
from contentos.rag.index import (
    BrandIndex,
    IndexRegistry,
    IngestResult,
    build_user_index,
    configure_index_registry,
    get_index_registry,
    reset_index_registry,
)
from contentos.rag.loaders import (
    LoadReport,
    load_brand_files,
    load_document,
    make_vision_describer,
)
from contentos.rag.naive import naive_answer
from contentos.rag.self_rag import self_rag_answer
from contentos.rag.splitter import split_documents
from contentos.rag.tool import RAG_ALLOWED_ROLES, RAG_TOOL_NAME, rag_tool

__all__ = [
    "BrandIndex",
    "DEFAULT_STRATEGY",
    "HOSTED_ALTERNATIVE",
    "IndexRegistry",
    "IngestResult",
    "LoadReport",
    "LoaderError",
    "RAG_ALLOWED_ROLES",
    "RAG_TOOL_NAME",
    "RagDependencyError",
    "RagError",
    "RagResult",
    "RetrievedChunk",
    "VectorStoreError",
    "agentic_answer",
    "agentic_search",
    "build_user_index",
    "compare_strategies",
    "configure_index_registry",
    "crag_answer",
    "get_index_registry",
    "load_brand_files",
    "load_document",
    "make_vision_describer",
    "naive_answer",
    "plan_retrieval",
    "rag_tool",
    "record_strategy_choice",
    "reset_index_registry",
    "self_rag_answer",
    "split_documents",
]
