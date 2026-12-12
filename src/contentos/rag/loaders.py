"""Load brand books from PDF, DOCX, plain text and images.

The local loaders are deliberately small and inspectable:

* ``pypdf`` for PDF text, one ``Document`` per page;
* ``python-docx`` for paragraphs and tables;
* ``open()`` for text and Markdown;
* ``MODEL_VISION`` for images, asked for a description, palette and layout.

``DoclingLoader`` is an optional path for complex tables and layout.  It is only
imported when a caller explicitly asks for it, so the base install has no
``docling`` dependency and a missing extra raises a clear error.
"""

from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from langchain_core.documents import Document

from contentos.rag.core import model_text
from contentos.rag.errors import LoaderError, RagDependencyError
from contentos.rag.prompts import rag_prompt

VisionCallable = Callable[[str, Path], str]

TEXT_SUFFIXES: frozenset[str] = frozenset(
    {".txt", ".md", ".markdown", ".csv", ".json", ".yaml", ".yml", ".log"}
)
IMAGE_SUFFIXES: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})
SUPPORTED_SUFFIXES: frozenset[str] = TEXT_SUFFIXES | {".pdf", ".docx"} | IMAGE_SUFFIXES


@dataclass(frozen=True)
class LoadReport:
    """What was loaded, what failed, and whether there was anything to index."""

    documents: tuple[Document, ...]
    errors: tuple[dict[str, str], ...] = ()

    @property
    def skipped(self) -> bool:
        return not self.documents

    @property
    def skipped_reason(self) -> str:
        if self.documents:
            return ""
        if self.errors:
            return "no supported brand file could be read"
        return "the creator has not uploaded a brand file"


def _metadata(path: Path, **extra: Any) -> dict[str, Any]:
    base = {"source": path.name, "path": str(path), "kind": "text"}
    base.update({key: value for key, value in extra.items() if value is not None})
    return base


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            return path.read_text(encoding="latin-1")
        except OSError as exc:
            raise LoaderError(f"cannot read {path.name}: {exc}") from exc
    except OSError as exc:
        raise LoaderError(f"cannot read {path.name}: {exc}") from exc


def load_text(path: Path) -> list[Document]:
    text = _read_text(path).strip()
    if not text:
        raise LoaderError(f"{path.name} is empty")
    return [Document(page_content=text, metadata=_metadata(path))]


def load_pdf(path: Path) -> list[Document]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise RagDependencyError("pypdf is required to read PDF files") from exc

    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise LoaderError(f"cannot open {path.name}: {exc}") from exc
    if getattr(reader, "is_encrypted", False):
        raise LoaderError(f"{path.name} is encrypted; upload an unlocked copy")

    documents: list[Document] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as exc:
            raise LoaderError(f"cannot read page {number} of {path.name}: {exc}") from exc
        if text:
            documents.append(
                Document(
                    page_content=text,
                    metadata=_metadata(path, page=number, kind="pdf"),
                )
            )
    if not documents:
        raise LoaderError(
            f"{path.name} has no extractable text; it may be a scanned PDF. "
            "Upload a text PDF or enable Docling."
        )
    return documents


def load_docx(path: Path) -> list[Document]:
    try:
        from docx import Document as DocxDocument
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise RagDependencyError("python-docx is required to read DOCX files") from exc

    try:
        document = DocxDocument(str(path))
    except Exception as exc:
        raise LoaderError(f"cannot open {path.name}: {exc}") from exc

    parts = [
        paragraph.text.strip()
        for paragraph in document.paragraphs
        if paragraph.text and paragraph.text.strip()
    ]
    for table_number, table in enumerate(document.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            parts.append(f"[table {table_number}]")
            parts.extend(rows)
    text = "\n".join(parts).strip()
    if not text:
        raise LoaderError(f"{path.name} has no paragraphs or tables")
    return [Document(page_content=text, metadata=_metadata(path, kind="docx"))]


def _dominant_palette(path: Path, count: int = 3) -> list[str]:
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow is already a dependency
        return []
    with Image.open(path) as image:
        preview = image.convert("RGB").resize((48, 48))
        colours = preview.getcolors(maxcolors=48 * 48) or []
    ranked = sorted(colours, key=lambda item: item[0], reverse=True)[:count]
    return ["#%02x%02x%02x" % colour for _, colour in ranked]


def _image_fallback(path: Path) -> str:
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow is already a dependency
        return "Image description unavailable: Pillow is not installed."
    with Image.open(path) as image:
        width, height = image.size
        image_format = (image.format or path.suffix.lstrip(".")).upper()
    palette = ", ".join(_dominant_palette(path)) or "unknown"
    return (
        f"Image description unavailable: MODEL_VISION is not configured.\n"
        f"Format: {image_format}; size: {width}x{height}.\n"
        f"Dominant palette (computed): {palette}.\n"
        "Typography, layout and imagery notes need the vision model."
    )


def describe_image(path: Path, vision: VisionCallable) -> str:
    """Ask the vision model for description, palette and layout notes."""
    try:
        description = vision(rag_prompt("brand-image-describer"), path).strip()
    except Exception as exc:
        raise LoaderError(f"vision description failed for {path.name}: {exc}") from exc
    return description or _image_fallback(path)


def load_image(path: Path, vision: VisionCallable | None = None) -> list[Document]:
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise RagDependencyError("Pillow is required to read brand images") from exc
    try:
        with Image.open(path) as image:
            width, height = image.size
            image_format = (image.format or path.suffix.lstrip(".")).upper()
    except Exception as exc:
        raise LoaderError(f"cannot open image {path.name}: {exc}") from exc

    description = describe_image(path, vision) if vision else _image_fallback(path)
    content = (
        f"Brand image: {path.name} ({image_format} {width}x{height})\n"
        f"{description}"
    )
    return [
        Document(
            page_content=content,
            metadata=_metadata(
                path,
                kind="image",
                width=width,
                height=height,
                image_format=image_format,
                vision=bool(vision),
            ),
        )
    ]


def load_with_docling(path: Path) -> list[Document]:
    """Optional Docling path for tables and layout; guarded import."""
    try:
        from langchain_docling.loader import DoclingLoader
    except ImportError as exc:
        raise RagDependencyError(
            "DoclingLoader needs the optional extra: "
            "pip install 'contentos[docling]' (docling + langchain-docling)"
        ) from exc
    try:
        documents = DoclingLoader(file_path=str(path)).load()
    except Exception as exc:
        raise LoaderError(f"Docling could not read {path.name}: {exc}") from exc
    for document in documents:
        document.metadata.update(_metadata(path, loader="docling"))
    return documents


def load_document(
    path: str | Path,
    *,
    vision: VisionCallable | None = None,
    use_docling: bool = False,
) -> list[Document]:
    """Load one file into LangChain ``Document`` objects."""
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        raise LoaderError(f"brand file not found: {file_path.name}")
    suffix = file_path.suffix.casefold()
    if suffix not in SUPPORTED_SUFFIXES:
        raise LoaderError(
            f"unsupported brand file {file_path.name!r}; use "
            f"{', '.join(sorted(SUPPORTED_SUFFIXES))}"
        )
    if use_docling and suffix in {".pdf", ".docx"}:
        return load_with_docling(file_path)
    if suffix == ".pdf":
        return load_pdf(file_path)
    if suffix == ".docx":
        return load_docx(file_path)
    if suffix in IMAGE_SUFFIXES:
        return load_image(file_path, vision)
    return load_text(file_path)


def _expand(paths: Iterable[str | Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            candidates = sorted(
                item
                for item in path.iterdir()
                if item.is_file() and item.suffix.casefold() in SUPPORTED_SUFFIXES
            )
        else:
            candidates = [path]
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                resolved = candidate
            if resolved not in seen:
                seen.add(resolved)
                found.append(candidate)
    return found


def load_brand_files(
    paths: Sequence[str | Path],
    *,
    vision: VisionCallable | None = None,
    use_docling: bool = False,
) -> LoadReport:
    """Load every uploaded file, collecting per-file errors instead of crashing."""
    documents: list[Document] = []
    errors: list[dict[str, str]] = []
    for path in _expand(paths):
        try:
            loaded = load_document(path, vision=vision, use_docling=use_docling)
        except (LoaderError, RagDependencyError) as exc:
            errors.append(
                {
                    "source": path.name,
                    "code": type(exc).__name__,
                    "message": str(exc),
                }
            )
            continue
        documents.extend(loaded)
    return LoadReport(documents=tuple(documents), errors=tuple(errors))


def make_vision_describer(model: Any) -> VisionCallable:
    """Turn a vision chat model into ``(prompt, path) -> text``.

    Images are sent as a data URI so a local file path never leaves the machine
    and no temporary public URL is created.
    """

    def describe(prompt: str, path: Path) -> str:
        mime = mimetypes.guess_type(path.name)[0] or "image/png"
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        message = {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{encoded}"},
                },
            ],
        }
        return model_text(model.invoke([message])).strip()

    return describe


__all__ = [
    "IMAGE_SUFFIXES",
    "LoadReport",
    "SUPPORTED_SUFFIXES",
    "TEXT_SUFFIXES",
    "VisionCallable",
    "describe_image",
    "load_brand_files",
    "load_document",
    "load_docx",
    "load_image",
    "load_pdf",
    "load_text",
    "load_with_docling",
    "make_vision_describer",
]
