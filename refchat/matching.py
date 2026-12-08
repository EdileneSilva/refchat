"""Match a local PDF to a Mendeley reference, by DOI or by title."""

import re
import unicodedata

DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)

# Very short titles ("Introduction", "Editorial") would match almost any PDF.
MIN_TITLE_LENGTH = 15


def normalize(text: str) -> str:
    """Lowercase, no accents, no punctuation, single spaces: 'Análise-de  Dados!' -> 'analise de dados'."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def compact(text: str) -> str:
    """normalize() without any spaces: 'Effects ofmicellar cata-\nlysis' -> 'effectsofmicellarcatalysis'.

    Titles in Mendeley sometimes lose spaces ("ofmicellar"), and PDFs break words
    at line ends ("cata-\nlysis"). Ignoring spaces makes both cases match.
    """
    return normalize(text).replace(" ", "")


def clean_doi(doi: str) -> str:
    doi = doi.strip().lower()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi)
    return doi.rstrip(".,;)]}")


class Matcher:
    def __init__(self, documents):
        """documents: rows with 'id', 'title' and 'doi' (from database.all_documents)."""
        self.by_doi = {clean_doi(d["doi"]): d["id"] for d in documents if d["doi"]}
        titles = [(compact(d["title"] or ""), d["id"]) for d in documents]
        # longest titles first, so "Deep learning for X" wins over "Deep learning"
        self.titles = sorted(
            (t for t in titles if len(t[0]) >= MIN_TITLE_LENGTH), key=lambda t: -len(t[0])
        )

    def match(self, pages: list[str], metadata_title: str = "") -> tuple[str | None, str | None]:
        """Return (document_id, 'doi' | 'title'), or (None, None) if nothing matched."""
        if not pages:
            return None, None

        # 1. DOI: only metadata and the first page, because later pages
        #    may contain DOIs of *cited* articles.
        for doi in DOI_PATTERN.findall(f"{metadata_title} {pages[0]}"):
            doc_id = self.by_doi.get(clean_doi(doi))
            if doc_id:
                return doc_id, "doi"

        # 2. Title: the reference title appears in the metadata or the first 2 pages
        #    (the first page is sometimes a cover page).
        haystack = f"{compact(metadata_title)} {compact(' '.join(pages[:2]))}"
        for title, doc_id in self.titles:
            if title in haystack:
                return doc_id, "title"

        return None, None
