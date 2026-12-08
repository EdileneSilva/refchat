"""Mendeley login (OAuth "Authorization code") and token storage.

The token is saved in dados/token.json. An access token lasts 1 hour; after that
we use the refresh token to get a new one without opening the browser again.
"""

import json
import secrets
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

from .config import API, REDIRECT_PORT, REDIRECT_URI, TOKEN_PATH


class LoginError(Exception):
    """Login problem. The message is shown to the user (in Portuguese)."""


def _wait_for_browser_code(client_id: str) -> str:
    """Open the browser on the Mendeley login page and wait for the authorization code."""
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

        def log_message(self, *_):  # silence the server log
            pass

    try:
        server = HTTPServer(("localhost", REDIRECT_PORT), Callback)
    except OSError:
        raise LoginError(
            f"A porta {REDIRECT_PORT} já está em uso. Feche outras janelas do programa e tente de novo."
        )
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
        raise LoginError(f"O Mendeley recusou o login: {result['error']}")
    if not result.get("code"):
        raise LoginError("Não recebi resposta do login a tempo. Tente de novo.")
    if result.get("state") != state:
        raise LoginError("Resposta de login inválida (state não confere). Tente de novo.")
    return result["code"]


class TokenManager:
    """Keeps a valid access token: loads it from disk, refreshes it, or logs in again."""

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token = self._load()

    def access_token(self) -> str:
        if self.token and time.time() < self.token["expires_at"] - 60:
            return self.token["access_token"]
        self.renew()
        return self.token["access_token"]

    def renew(self) -> None:
        """Try the refresh token first; if that fails, open the browser login."""
        if self.token and self.token.get("refresh_token"):
            try:
                self._refresh()
                return
            except LoginError:
                pass  # refresh token expired or revoked: log in again
        self.login()

    def login(self) -> None:
        code = _wait_for_browser_code(self.client_id)
        self.token = self._request_token({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
        })
        self._save()
        print("Login feito com sucesso!\n")

    def _refresh(self) -> None:
        old_refresh = self.token["refresh_token"]
        token = self._request_token({
            "grant_type": "refresh_token",
            "refresh_token": old_refresh,
            "redirect_uri": REDIRECT_URI,
        })
        token.setdefault("refresh_token", old_refresh)
        self.token = token
        self._save()

    def _request_token(self, data: dict) -> dict:
        response = requests.post(
            f"{API}/oauth/token", data=data,
            auth=(self.client_id, self.client_secret), timeout=30,
        )
        if response.status_code != 200:
            raise LoginError(
                f"O Mendeley não aceitou o login (erro {response.status_code}). Tente entrar de novo."
            )
        token = response.json()
        token["expires_at"] = time.time() + token.get("expires_in", 3600)
        return token

    def _load(self) -> dict | None:
        try:
            return json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return None

    def _save(self) -> None:
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(json.dumps(self.token), encoding="utf-8")
