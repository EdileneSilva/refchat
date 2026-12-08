"""
Fase 0 - Teste da API do Mendeley.

O que este script faz:
  1. Abre o navegador para você fazer login no Mendeley.
  2. Lista todas as referências da sua biblioteca.
  3. Conta quantas têm PDF salvo na nuvem do Mendeley.
  4. Baixa 1 PDF de exemplo para dados/teste/.
  5. Salva um relatório CSV com as referências SEM PDF.

Antes de rodar:
  - Copie .env.example para .env e preencha MENDELEY_CLIENT_ID e MENDELEY_CLIENT_SECRET.
  - pip install -r requirements.txt

Rodar:
  python fase0_teste_mendeley.py
"""

import csv
import os
import re
import secrets
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests
from dotenv import load_dotenv

API = "https://api.mendeley.com"
REDIRECT_PORT = 8585
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
PASTA_DADOS = Path(__file__).parent / "dados" / "teste"


# ---------------------------------------------------------------------------
# 1. Login (OAuth "Authorization code")
# ---------------------------------------------------------------------------

def fazer_login(client_id: str, client_secret: str) -> str:
    """Abre o navegador, espera o Mendeley devolver o código e troca por um token."""
    state = secrets.token_urlsafe(16)
    resultado = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            if url.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            params = urllib.parse.parse_qs(url.query)
            resultado["code"] = params.get("code", [None])[0]
            resultado["state"] = params.get("state", [None])[0]
            resultado["error"] = params.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                "<h2>Pronto! Pode fechar esta aba e voltar ao programa.</h2>".encode("utf-8")
            )

        def log_message(self, *args):  # silencia o log do servidor
            pass

    servidor = HTTPServer(("localhost", REDIRECT_PORT), Callback)
    servidor.timeout = 1

    url_login = f"{API}/oauth/authorize?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "all",
        "state": state,
    })
    print("Abrindo o navegador para login no Mendeley...")
    print(f"(Se não abrir sozinho, copie este link no navegador:)\n{url_login}\n")
    webbrowser.open(url_login)

    # Espera até 5 minutos pelo retorno do navegador
    for _ in range(300):
        servidor.handle_request()
        if "code" in resultado or resultado.get("error"):
            break
    servidor.server_close()

    if resultado.get("error"):
        sys.exit(f"O Mendeley recusou o login: {resultado['error']}")
    if not resultado.get("code"):
        sys.exit("Não recebi resposta do login a tempo. Tente de novo.")
    if resultado.get("state") != state:
        sys.exit("Resposta de login inválida (state não confere). Tente de novo.")

    resposta = requests.post(
        f"{API}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": resultado["code"],
            "redirect_uri": REDIRECT_URI,
        },
        auth=(client_id, client_secret),
        timeout=30,
    )
    if resposta.status_code != 200:
        sys.exit(f"Erro ao obter o token ({resposta.status_code}): {resposta.text}")
    print("Login feito com sucesso!\n")
    return resposta.json()["access_token"]


# ---------------------------------------------------------------------------
# 2. Chamadas à API com paginação
# ---------------------------------------------------------------------------

def buscar_todas_paginas(sessao: requests.Session, url: str, params: dict, accept: str) -> list:
    """Segue o header Link rel="next" até acabar."""
    itens = []
    proxima = url
    while proxima:
        r = sessao.get(proxima, params=params, headers={"Accept": accept}, timeout=60)
        if r.status_code != 200:
            sys.exit(f"Erro na API ({r.status_code}) em {proxima}: {r.text[:300]}")
        itens.extend(r.json())
        print(f"  ... {len(itens)} itens carregados", end="\r")
        proxima = r.links.get("next", {}).get("url")
        params = None  # a URL "next" já traz os parâmetros
    print()
    return itens


def nome_arquivo_seguro(texto: str) -> str:
    texto = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", texto)  # caracteres proibidos no Windows
    return texto.strip()[:120] or "arquivo"


def descrever(doc: dict) -> str:
    autores = doc.get("authors") or []
    primeiro = autores[0].get("last_name", "?") if autores else "?"
    if len(autores) > 1:
        primeiro += " et al."
    return f"{primeiro} ({doc.get('year', 's.d.')}) - {doc.get('title', '(sem título)')}"


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    load_dotenv()
    client_id = os.getenv("MENDELEY_CLIENT_ID")
    client_secret = os.getenv("MENDELEY_CLIENT_SECRET")
    if not client_id or not client_secret:
        sys.exit("Preencha MENDELEY_CLIENT_ID e MENDELEY_CLIENT_SECRET no arquivo .env")

    token = fazer_login(client_id, client_secret)
    sessao = requests.Session()
    sessao.headers["Authorization"] = f"Bearer {token}"

    print("Buscando referências...")
    documentos = buscar_todas_paginas(
        sessao, f"{API}/documents", {"limit": 500, "view": "bib"},
        "application/vnd.mendeley-document.1+json",
    )

    print("Buscando arquivos anexados...")
    arquivos = buscar_todas_paginas(
        sessao, f"{API}/files", {"limit": 500},
        "application/vnd.mendeley-file.1+json",
    )

    pdfs = [a for a in arquivos if a.get("mime_type") == "application/pdf"]
    docs_com_pdf = {a["document_id"] for a in pdfs}
    sem_pdf = [d for d in documentos if d["id"] not in docs_com_pdf]

    total = len(documentos)
    com = total - len(sem_pdf)
    print("\n================ RESULTADO ================")
    print(f"Referências na biblioteca : {total}")
    if total:
        print(f"Com PDF na nuvem          : {com} ({com / total:.0%})")
        print(f"Sem PDF na nuvem          : {len(sem_pdf)} ({len(sem_pdf) / total:.0%})")
    print(f"Arquivos anexados (todos) : {len(arquivos)}  |  PDFs: {len(pdfs)}")
    print("===========================================\n")

    PASTA_DADOS.mkdir(parents=True, exist_ok=True)

    # Relatório das referências sem PDF
    relatorio = PASTA_DADOS / "referencias_sem_pdf.csv"
    with open(relatorio, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig abre bem no Excel
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "ano", "titulo", "doi"])
        for d in sem_pdf:
            w.writerow([d["id"], d.get("year", ""), d.get("title", ""),
                        (d.get("identifiers") or {}).get("doi", "")])
    print(f"Lista de referências sem PDF salva em: {relatorio}")

    # Baixar 1 PDF de exemplo
    if pdfs:
        arquivo = pdfs[0]
        doc = next((d for d in documentos if d["id"] == arquivo["document_id"]), {})
        print(f"\nBaixando PDF de exemplo: {descrever(doc)}")
        r = sessao.get(f"{API}/files/{arquivo['id']}", timeout=120)  # segue o redirecionamento
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            destino = PASTA_DADOS / nome_arquivo_seguro(arquivo.get("file_name") or "exemplo.pdf")
            destino.write_bytes(r.content)
            print(f"PDF salvo em: {destino} ({len(r.content) / 1024:.0f} KB)")
        else:
            print(f"Não consegui baixar o PDF ({r.status_code}): {r.text[:200]}")
    else:
        print("\nNenhum PDF na nuvem para baixar de exemplo.")

    print("\nFase 0 concluída. Anote os números acima e compartilhe!")


if __name__ == "__main__":
    main()
