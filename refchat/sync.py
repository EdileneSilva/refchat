"""Synchronization: Mendeley -> local database, and local PDF folder -> local database.

Incremental: a PDF whose content (SHA-1) is already in the database is neither
downloaded nor read again. Each PDF is saved as soon as it is processed, so if the
program is interrupted, the next run continues where it stopped.
"""

import csv
import time
from pathlib import Path

from . import database as db
from .config import DATA_DIR, PDF_DIR
from .matching import Matcher
from .mendeley import MendeleyClient, MendeleyError
from .pdf_text import extract, file_sha1

PAUSE_BETWEEN_DOWNLOADS = 0.3  # seconds; be gentle with the Mendeley rate limit


def describe(doc: dict) -> str:
    """'Silva et al. (2020) - Title' for progress messages. doc comes from the Mendeley API,
    which leaves out empty fields (e.g. no "authors" key at all)."""
    authors = doc.get("authors") or []
    first = authors[0].get("last_name", "?") if authors else "?"
    if len(authors) > 1:
        first += " et al."
    title = doc.get("title") or "(sem título)"
    return f"{first} ({doc.get('year') or 's.d.'}) - {title[:80]}"


# ---------------------------------------------------------------------------
# Mendeley
# ---------------------------------------------------------------------------

def sync_mendeley(conn, client: MendeleyClient, pdf_dir: Path = PDF_DIR) -> None:
    print("Buscando referências no Mendeley...")
    documents = client.list_documents()
    remote_doc_ids = {d["id"] for d in documents}
    for d in documents:
        db.save_document(conn, d)
    removed = db.delete_documents_except(conn, remote_doc_ids)
    conn.commit()
    print(f"{len(documents)} referências atualizadas"
          + (f" ({removed} apagadas no Mendeley foram removidas)" if removed else "") + ".\n")

    print("Buscando a lista de PDFs no Mendeley...")
    pdfs = [
        f for f in client.list_files()
        if f.get("mime_type") == "application/pdf" and f.get("document_id") in remote_doc_ids
    ]

    # PDFs removed from Mendeley: forget them too
    remote_file_ids = {f["id"] for f in pdfs}
    for file_id in db.mendeley_file_ids(conn):
        if file_id not in remote_file_ids:
            db.forget_mendeley_file(conn, file_id)
    conn.commit()

    new = [f for f in pdfs if not db.have_mendeley_file(conn, f["id"])]
    print(f"{len(pdfs)} PDFs no Mendeley, {len(new)} novos para baixar.\n")

    docs_by_id = {d["id"]: d for d in documents}
    for i, f in enumerate(new, start=1):
        print(f"  [{i}/{len(new)}] {describe(docs_by_id[f['document_id']])}")
        downloaded = pdf_dir / f"download_{f['id']}.pdf"
        try:
            client.download_file(f["id"], downloaded)
        except MendeleyError as e:
            print(f"      Aviso: {e} Vou tentar de novo na próxima sincronização.")
            continue
        sha1 = file_sha1(downloaded)
        target = pdf_dir / f"{sha1}.pdf"
        downloaded.replace(target)

        known = db.get_file(conn, sha1)
        # Read the PDF unless we already have this exact content from Mendeley
        # (duplicate reference). If we only had it from the local folder,
        # Mendeley becomes its origin: the reference link there is certain.
        if known is None or known["origin"] != "mendeley":
            text = extract(target)
            db.save_file(
                conn, sha1=sha1, document_id=f["document_id"], origin="mendeley", path=target,
                status=text.status, pages=text.pages, error=text.error,
                file_name=f.get("file_name"), match_method="mendeley",
            )
            _warn_if_problem(text)
        db.link_mendeley_file(conn, f["id"], f["document_id"], sha1)
        conn.commit()
        time.sleep(PAUSE_BETWEEN_DOWNLOADS)
    print()

    _remove_unused_pdfs(conn, pdf_dir)


def _remove_unused_pdfs(conn, pdf_dir: Path) -> None:
    """Delete from dados/pdfs/ what the database no longer uses (removed PDFs, interrupted downloads)."""
    used = {row["path"] for row in db.files_from(conn, "mendeley")}
    for path in [*pdf_dir.glob("*.pdf"), *pdf_dir.glob("*.part")]:
        if str(path) not in used:
            path.unlink()


# ---------------------------------------------------------------------------
# Local folder
# ---------------------------------------------------------------------------

def sync_local_folder(conn, folder: Path) -> None:
    print(f"Lendo PDFs da pasta: {folder}")
    matcher = Matcher(db.all_documents(conn))

    # Forget PDFs that were deleted from disk
    for row in db.files_from(conn, "local"):
        if not Path(row["path"]).exists():
            db.delete_file(conn, row["sha1"])
    conn.commit()

    paths = sorted(p for p in folder.rglob("*") if p.suffix.lower() == ".pdf" and p.is_file())
    print(f"{len(paths)} PDFs encontrados.\n")

    for i, path in enumerate(paths, start=1):
        sha1 = file_sha1(path)
        row = db.get_file(conn, sha1)

        if row is not None:
            # Already known (from Mendeley or a previous run).
            if row["origin"] == "local" and not Path(row["path"]).exists():
                conn.execute("UPDATE files SET path = ? WHERE sha1 = ?", (str(path), sha1))
            if row["document_id"] is None:
                # maybe the reference was added to Mendeley since last time
                doc_id, method = matcher.match(db.get_pages(conn, sha1))
                if doc_id:
                    conn.execute(
                        "UPDATE files SET document_id = ?, match_method = ? WHERE sha1 = ?",
                        (doc_id, method, sha1),
                    )
            conn.commit()
            continue

        print(f"  [{i}/{len(paths)}] {path.name}")
        text = extract(path)
        doc_id, method = matcher.match(text.pages, text.metadata_title)
        db.save_file(
            conn, sha1=sha1, document_id=doc_id, origin="local", path=path,
            status=text.status, pages=text.pages, error=text.error,
            file_name=path.name, match_method=method,
        )
        conn.commit()
        _warn_if_problem(text)
        if doc_id is None and text.status == "ok":
            print("      Aviso: não encontrei a referência deste PDF no Mendeley.")
    print()


def _warn_if_problem(text) -> None:
    if text.status == "scanned":
        print("      Aviso: PDF escaneado (sem texto). Por enquanto ele será ignorado.")
    elif text.status == "error":
        print(f"      Aviso: {text.error}")


# ---------------------------------------------------------------------------
# Final report
# ---------------------------------------------------------------------------

def print_report(conn, data_dir: Path = DATA_DIR) -> None:
    def count(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    total = count("SELECT COUNT(*) FROM documents")
    with_text = count(
        "SELECT COUNT(DISTINCT d.document_id) FROM document_files d "
        "JOIN files f ON f.sha1 = d.sha1 WHERE f.status = 'ok'"
    )
    from_mendeley = count(
        "SELECT COUNT(DISTINCT m.document_id) FROM mendeley_files m "
        "JOIN files f ON f.sha1 = m.sha1 WHERE f.status = 'ok'"
    )
    from_folder = count(
        "SELECT COUNT(DISTINCT document_id) FROM files WHERE status = 'ok' AND origin = 'local' "
        "AND document_id NOT IN (SELECT m.document_id FROM mendeley_files m "
        "JOIN files f ON f.sha1 = m.sha1 WHERE f.status = 'ok')"
    )
    scanned = count("SELECT COUNT(*) FROM files WHERE status = 'scanned'")
    errors = count("SELECT COUNT(*) FROM files WHERE status = 'error'")
    unmatched = conn.execute(
        "SELECT path FROM files WHERE origin = 'local' AND document_id IS NULL AND status = 'ok' ORDER BY path"
    ).fetchall()
    without_pdf = conn.execute(
        "SELECT * FROM documents WHERE id NOT IN "
        "(SELECT d.document_id FROM document_files d JOIN files f ON f.sha1 = d.sha1 WHERE f.status = 'ok') "
        "ORDER BY year, title"
    ).fetchall()

    def pct(n: int) -> str:
        return f" ({n / total:.0%})" if total else ""

    print("================ RESULTADO ================")
    print(f"Referências na biblioteca      : {total}")
    print(f"Com PDF pronto para a IA       : {with_text}{pct(with_text)}")
    print(f"   - PDF do Mendeley           : {from_mendeley}")
    print(f"   - PDF da pasta local        : {from_folder}")
    print(f"Sem PDF com texto              : {len(without_pdf)}{pct(len(without_pdf))}")
    if scanned:
        print(f"PDFs escaneados (precisam OCR) : {scanned}")
    if errors:
        print(f"PDFs que não abriram           : {errors}")
    if unmatched:
        print(f"PDFs da pasta sem referência   : {len(unmatched)}")
    print("===========================================\n")

    data_dir.mkdir(parents=True, exist_ok=True)
    report = data_dir / "referencias_sem_pdf.csv"
    with open(report, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig opens cleanly in Excel
        w = csv.writer(f, delimiter=";")
        w.writerow(["ano", "titulo", "doi"])
        for d in without_pdf:
            w.writerow([d["year"] or "", d["title"] or "", d["doi"] or ""])
    print(f"Lista de referências sem PDF salva em: {report}")

    if unmatched:
        report = data_dir / "pdfs_sem_referencia.csv"
        with open(report, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["arquivo"])
            for row in unmatched:
                w.writerow([row["path"]])
        print(f"Lista de PDFs da pasta sem referência salva em: {report}")
