"""Calls to the Mendeley API: pagination, rate limit and file download."""

import time
from pathlib import Path

import requests

from .auth import TokenManager
from .config import API

DOCUMENT_TYPE = "application/vnd.mendeley-document.1+json"
FILE_TYPE = "application/vnd.mendeley-file.1+json"


class MendeleyError(Exception):
    """API problem. The message is shown to the user (in Portuguese)."""


class MendeleyClient:
    def __init__(self, tokens: TokenManager):
        self.tokens = tokens
        self.session = requests.Session()

    def _get(self, url: str, params=None, accept=None, stream=False, timeout=60) -> requests.Response:
        """GET with the token. Renews the token on 401 and waits when Mendeley asks (429)."""
        renewed = False
        for attempt in range(6):
            headers = {"Authorization": f"Bearer {self.tokens.access_token()}"}
            if accept:
                headers["Accept"] = accept
            r = self.session.get(url, params=params, headers=headers, stream=stream, timeout=timeout)

            if r.status_code == 401 and not renewed:
                r.close()
                self.tokens.renew()
                renewed = True
                continue
            if r.status_code == 429 or r.status_code >= 500:
                r.close()
                wait = _seconds_to_wait(r, attempt)
                print(f"\n  O Mendeley pediu uma pausa. Esperando {wait} s...")
                time.sleep(wait)
                continue
            return r
        raise MendeleyError("O Mendeley não está respondendo agora. Tente de novo mais tarde.")

    def _get_all_pages(self, path: str, params: dict, accept: str) -> list:
        """Follow the Link rel="next" header until there are no more pages."""
        items = []
        next_url = f"{API}{path}"
        while next_url:
            r = self._get(next_url, params=params, accept=accept)
            if r.status_code != 200:
                raise MendeleyError(f"Erro na API do Mendeley ({r.status_code}): {r.text[:200]}")
            items.extend(r.json())
            print(f"  ... {len(items)} itens carregados", end="\r")
            next_url = r.links.get("next", {}).get("url")
            params = None  # the "next" URL already carries the parameters
        print()
        return items

    def list_documents(self) -> list[dict]:
        return self._get_all_pages("/documents", {"limit": 500, "view": "all"}, DOCUMENT_TYPE)

    def list_files(self) -> list[dict]:
        return self._get_all_pages("/files", {"limit": 500}, FILE_TYPE)

    def download_file(self, file_id: str, target: Path) -> None:
        """Download a file. Saves to a .part file first so an interrupted download leaves no broken PDF."""
        r = self._get(f"{API}/files/{file_id}", stream=True, timeout=120)  # follows the redirect
        if r.status_code != 200:
            raise MendeleyError(f"Não consegui baixar o PDF (erro {r.status_code}).")
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        with open(partial, "wb") as f:
            for chunk in r.iter_content(chunk_size=64 * 1024):
                f.write(chunk)
        with open(partial, "rb") as f:
            if b"%PDF" not in f.read(1024):
                partial.unlink()
                raise MendeleyError("O arquivo baixado não é um PDF válido.")
        partial.replace(target)


def _seconds_to_wait(r: requests.Response, attempt: int) -> int:
    try:
        return min(int(r.headers["Retry-After"]), 300)
    except (KeyError, ValueError):
        return min(5 * 2 ** attempt, 120)
