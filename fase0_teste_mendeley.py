"""
Phase 0 - Mendeley API test.

What this script does:
  1. Opens the browser so you can log in to Mendeley.
  2. Lists every reference in your library.
  3. Counts how many have a PDF stored in the Mendeley cloud.
  4. Downloads 1 sample PDF to dados/teste/.
  5. Saves a CSV report with the references that have NO PDF.

Before running:
  - Copy .env.example to .env and fill in MENDELEY_CLIENT_ID and MENDELEY_CLIENT_SECRET.
  - pip install -r requirements.txt

Run:
  python fase0_teste_mendeley.py

Note: messages shown to the user stay in Portuguese (see CLAUDE.md).
"""

import csv
import os
import re
import secrets
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests
from dotenv import load_dotenv

API = "https://api.mendeley.com"
REDIRECT_PORT = 8585
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
DATA_DIR = Path(__file__).parent / "dados" / "teste"


# ---------------------------------------------------------------------------
# 1. Login (OAuth "Authorization code")
# ---------------------------------------------------------------------------

def login(client_id: str, client_secret: str) -> str:
    """Open the browser, wait for Mendeley to send back the code and exchange it for a token."""
    state = secrets.token_urlsafe(16)
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            if url.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            params = urllib.parse.parse_qs(url.query)
            result["code"] = params.get("code", [None])[0]
            result["state"] = params.get("state", [None])[0]
            result["error"] = params.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                "<h2>Pronto! Pode fechar esta aba e voltar ao programa.</h2>".encode("utf-8")
            )

        def log_message(self, *args):  # silence the server log
            pass

    server = HTTPServer(("localhost", REDIRECT_PORT), Callback)
    server.timeout = 1

    login_url = f"{API}/oauth/authorize?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "all",
        "state": state,
    })
    print("Abrindo o navegador para login no Mendeley...")
    print(f"(Se não abrir sozinho, copie este link no navegador:)\n{login_url}\n")
    webbrowser.open(login_url)

    # Wait up to 5 minutes for the browser to come back
    for _ in range(300):
        server.handle_request()
        if "code" in result or result.get("error"):
            break
    server.server_close()

    if result.get("error"):
        sys.exit(f"O Mendeley recusou o login: {result['error']}")
    if not result.get("code"):
        sys.exit("Não recebi resposta do login a tempo. Tente de novo.")
    if result.get("state") != state:
        sys.exit("Resposta de login inválida (state não confere). Tente de novo.")

    response = requests.post(
        f"{API}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": result["code"],
            "redirect_uri": REDIRECT_URI,
        },
        auth=(client_id, client_secret),
        timeout=30,
    )
    if response.status_code != 200:
        sys.exit(f"Erro ao obter o token ({response.status_code}): {response.text}")
    print("Login feito com sucesso!\n")
    return response.json()["access_token"]


# ---------------------------------------------------------------------------
# 2. API calls with pagination
# ---------------------------------------------------------------------------

def fetch_all_pages(session: requests.Session, url: str, params: dict, accept: str) -> list:
    """Follow the Link rel="next" header until there are no more pages."""
    items = []
    next_url = url
    while next_url:
        r = session.get(next_url, params=params, headers={"Accept": accept}, timeout=60)
        if r.status_code != 200:
            sys.exit(f"Erro na API ({r.status_code}) em {next_url}: {r.text[:300]}")
        items.extend(r.json())
        print(f"  ... {len(items)} itens carregados", end="\r")
        next_url = r.links.get("next", {}).get("url")
        params = None  # the "next" URL already carries the parameters
    print()
    return items


def safe_filename(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text)  # characters forbidden on Windows
    return text.strip()[:120] or "arquivo"


def describe(doc: dict) -> str:
    authors = doc.get("authors") or []
    first = authors[0].get("last_name", "?") if authors else "?"
    if len(authors) > 1:
        first += " et al."
    return f"{first} ({doc.get('year', 's.d.')}) - {doc.get('title', '(sem título)')}"


# ---------------------------------------------------------------------------
# Main program
# ---------------------------------------------------------------------------

def main():
    load_dotenv()
    client_id = os.getenv("MENDELEY_CLIENT_ID")
    client_secret = os.getenv("MENDELEY_CLIENT_SECRET")
    if not client_id or not client_secret:
        sys.exit("Preencha MENDELEY_CLIENT_ID e MENDELEY_CLIENT_SECRET no arquivo .env")

    token = login(client_id, client_secret)
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {token}"

    print("Buscando referências...")
    documents = fetch_all_pages(
        session, f"{API}/documents", {"limit": 500, "view": "bib"},
        "application/vnd.mendeley-document.1+json",
    )

    print("Buscando arquivos anexados...")
    files = fetch_all_pages(
        session, f"{API}/files", {"limit": 500},
        "application/vnd.mendeley-file.1+json",
    )

    pdfs = [f for f in files if f.get("mime_type") == "application/pdf"]
    docs_with_pdf = {f["document_id"] for f in pdfs}
    without_pdf = [d for d in documents if d["id"] not in docs_with_pdf]

    total = len(documents)
    with_pdf = total - len(without_pdf)
    print("\n================ RESULTADO ================")
    print(f"Referências na biblioteca : {total}")
    if total:
        print(f"Com PDF na nuvem          : {with_pdf} ({with_pdf / total:.0%})")
        print(f"Sem PDF na nuvem          : {len(without_pdf)} ({len(without_pdf) / total:.0%})")
    print(f"Arquivos anexados (todos) : {len(files)}  |  PDFs: {len(pdfs)}")
    print("===========================================\n")

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Report of references without a PDF
    report = DATA_DIR / "referencias_sem_pdf.csv"
    with open(report, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig opens cleanly in Excel
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "ano", "titulo", "doi"])
        for d in without_pdf:
            w.writerow([d["id"], d.get("year", ""), d.get("title", ""),
                        (d.get("identifiers") or {}).get("doi", "")])
    print(f"Lista de referências sem PDF salva em: {report}")

    # Download 1 sample PDF
    if pdfs:
        file = pdfs[0]
        doc = next((d for d in documents if d["id"] == file["document_id"]), {})
        print(f"\nBaixando PDF de exemplo: {describe(doc)}")
        r = session.get(f"{API}/files/{file['id']}", timeout=120)  # follows the redirect
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            target = DATA_DIR / safe_filename(file.get("file_name") or "exemplo.pdf")
            target.write_bytes(r.content)
            print(f"PDF salvo em: {target} ({len(r.content) / 1024:.0f} KB)")
        else:
            print(f"Não consegui baixar o PDF ({r.status_code}): {r.text[:200]}")
    else:
        print("\nNenhum PDF na nuvem para baixar de exemplo.")

    print("\nFase 0 concluída. Anote os números acima e compartilhe!")


if __name__ == "__main__":
    main()
