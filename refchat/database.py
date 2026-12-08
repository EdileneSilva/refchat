"""Local SQLite database: references, PDFs and the text of each page.

Each PDF is identified by the SHA-1 of its content, which we compute ourselves.
(Mendeley's "filehash" is NOT the SHA-1 of the file, so we don't use it.)
So the same PDF found in the Mendeley cloud and in the local folder is stored once.
"""

import json
import sqlite3
from pathlib import Path

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id            TEXT PRIMARY KEY,   -- Mendeley document id
    title         TEXT,
    year          INTEGER,
    authors       TEXT,               -- JSON: [{"first_name": ..., "last_name": ...}]
    doi           TEXT,
    source        TEXT,               -- journal / book
    type          TEXT,
    abstract      TEXT,
    last_modified TEXT,
    raw_json      TEXT                -- everything Mendeley returned
);

CREATE TABLE IF NOT EXISTS files (
    sha1             TEXT PRIMARY KEY,
    document_id      TEXT,            -- NULL = local PDF not matched to any reference
    origin           TEXT NOT NULL,   -- 'mendeley' or 'local'
    file_name        TEXT,
    path             TEXT NOT NULL,   -- where the PDF is on disk
    match_method     TEXT,            -- 'mendeley', 'doi' or 'title'
    status           TEXT NOT NULL,   -- 'ok', 'scanned' (no text) or 'error'
    error            TEXT,
    n_pages          INTEGER
);

-- Every PDF in the Mendeley cloud and which content (sha1) it has. Usually one row per
-- file; two rows can share a sha1 when duplicate references have the same PDF.
CREATE TABLE IF NOT EXISTS mendeley_files (
    file_id     TEXT PRIMARY KEY,     -- Mendeley file id
    document_id TEXT NOT NULL,
    sha1        TEXT NOT NULL
);

-- (document, PDF) pairs, including duplicate references that share a PDF.
CREATE VIEW IF NOT EXISTS document_files AS
    SELECT document_id, sha1 FROM files WHERE document_id IS NOT NULL
    UNION
    SELECT document_id, sha1 FROM mendeley_files;

CREATE TABLE IF NOT EXISTS pages (
    file_sha1 TEXT NOT NULL,
    page      INTEGER NOT NULL,       -- starts at 1, like the page number shown in a PDF reader
    text      TEXT NOT NULL,
    PRIMARY KEY (file_sha1, page)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


# Increase when SCHEMA changes in a way old databases can't follow.
SCHEMA_VERSION = 2


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        _rebuild(conn)
    conn.executescript(SCHEMA)
    return conn


def _rebuild(conn) -> None:
    """Old database format: drop everything except the settings and start again."""
    old = conn.execute(
        "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view') AND name != 'settings'"
    ).fetchall()
    if old:
        print("Aviso: o formato do banco de dados mudou. Vou recriá-lo "
              "(os PDFs serão baixados e lidos de novo).\n")
    for row in old:
        conn.execute(f'DROP {row["type"].upper()} IF EXISTS "{row["name"]}"')
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


# --- settings ---------------------------------------------------------------

def get_setting(conn, key: str) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_setting(conn, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))


# --- documents --------------------------------------------------------------

def save_document(conn, doc: dict) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO documents
           (id, title, year, authors, doi, source, type, abstract, last_modified, raw_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            doc["id"],
            doc.get("title"),
            doc.get("year"),
            json.dumps(doc.get("authors") or [], ensure_ascii=False),
            (doc.get("identifiers") or {}).get("doi"),
            doc.get("source"),
            doc.get("type"),
            doc.get("abstract"),
            doc.get("last_modified"),
            json.dumps(doc, ensure_ascii=False),
        ),
    )


def delete_documents_except(conn, keep_ids: set[str]) -> int:
    """Remove references that were deleted in Mendeley. Returns how many were removed."""
    old_ids = {row["id"] for row in conn.execute("SELECT id FROM documents")} - keep_ids
    for doc_id in old_ids:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        # local PDFs go back to "unmatched" so they can be matched again later
        conn.execute(
            "UPDATE files SET document_id = NULL, match_method = NULL "
            "WHERE document_id = ? AND origin = 'local'",
            (doc_id,),
        )
    return len(old_ids)


def all_documents(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM documents").fetchall()


# --- files and pages ----------------------------------------------------------

def get_file(conn, sha1: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM files WHERE sha1 = ?", (sha1,)).fetchone()


def files_from(conn, origin: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM files WHERE origin = ?", (origin,)).fetchall()


def save_file(conn, *, sha1, document_id, origin, path, status, pages,
              file_name=None, match_method=None, error=None) -> None:
    """Save a PDF and the text of its pages (replacing any previous version)."""
    conn.execute(
        """INSERT OR REPLACE INTO files
           (sha1, document_id, origin, file_name, path, match_method, status, error, n_pages)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (sha1, document_id, origin, file_name, str(path), match_method, status, error, len(pages)),
    )
    conn.execute("DELETE FROM pages WHERE file_sha1 = ?", (sha1,))
    conn.executemany(
        "INSERT INTO pages (file_sha1, page, text) VALUES (?, ?, ?)",
        [(sha1, number, text) for number, text in enumerate(pages, start=1)],
    )


def delete_file(conn, sha1: str) -> None:
    conn.execute("DELETE FROM pages WHERE file_sha1 = ?", (sha1,))
    conn.execute("DELETE FROM files WHERE sha1 = ?", (sha1,))


def get_pages(conn, sha1: str) -> list[str]:
    rows = conn.execute(
        "SELECT text FROM pages WHERE file_sha1 = ? ORDER BY page", (sha1,)
    ).fetchall()
    return [row["text"] for row in rows]


# --- Mendeley files -----------------------------------------------------------

def mendeley_file_ids(conn) -> list[str]:
    return [row["file_id"] for row in conn.execute("SELECT file_id FROM mendeley_files")]


def have_mendeley_file(conn, file_id: str) -> bool:
    """True if this Mendeley file was already downloaded and is still on disk."""
    row = conn.execute(
        "SELECT f.path FROM mendeley_files m JOIN files f ON f.sha1 = m.sha1 WHERE m.file_id = ?",
        (file_id,),
    ).fetchone()
    return row is not None and Path(row["path"]).exists()


def link_mendeley_file(conn, file_id: str, document_id: str, sha1: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO mendeley_files (file_id, document_id, sha1) VALUES (?, ?, ?)",
        (file_id, document_id, sha1),
    )


def forget_mendeley_file(conn, file_id: str) -> None:
    """A PDF was removed from Mendeley. Delete it here too, unless another reference still uses it."""
    row = conn.execute("SELECT sha1 FROM mendeley_files WHERE file_id = ?", (file_id,)).fetchone()
    if row is None:
        return
    sha1 = row["sha1"]
    conn.execute("DELETE FROM mendeley_files WHERE file_id = ?", (file_id,))
    other = conn.execute(
        "SELECT document_id FROM mendeley_files WHERE sha1 = ? LIMIT 1", (sha1,)
    ).fetchone()
    if other:
        conn.execute(
            "UPDATE files SET document_id = ? WHERE sha1 = ? AND origin = 'mendeley'",
            (other["document_id"], sha1),
        )
    else:
        f = get_file(conn, sha1)
        if f is not None and f["origin"] == "mendeley":
            delete_file(conn, sha1)
