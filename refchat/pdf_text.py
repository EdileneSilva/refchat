"""Text extraction from PDFs with PyMuPDF, one string per page."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)  # don't flood the terminal with warnings from broken PDFs

# Below this average of characters per page we assume the PDF is a scanned image.
MIN_CHARS_PER_PAGE = 200


@dataclass
class PdfText:
    status: str                       # 'ok', 'scanned' or 'error'
    pages: list[str] = field(default_factory=list)
    metadata_title: str = ""
    error: str | None = None          # message for the user, in Portuguese


def extract(path: Path) -> PdfText:
    try:
        with pymupdf.open(path) as pdf:
            if pdf.needs_pass:
                return PdfText("error", error="PDF protegido por senha")
            pages = [page.get_text() for page in pdf]
            title = (pdf.metadata or {}).get("title") or ""
    except Exception:  # damaged or unreadable PDF
        return PdfText("error", error="Não foi possível abrir o PDF (arquivo danificado ou não é um PDF).")

    chars = sum(len(p.strip()) for p in pages)
    if not pages or chars / len(pages) < MIN_CHARS_PER_PAGE:
        return PdfText("scanned", pages, title)
    return PdfText("ok", pages, title)


def file_sha1(path: Path) -> str:
    """SHA-1 of the file content: identifies a PDF even if it is renamed or moved."""
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
