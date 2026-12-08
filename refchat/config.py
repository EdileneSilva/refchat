"""Paths and settings shared by the whole project."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "dados"          # user data, kept out of git
PDF_DIR = DATA_DIR / "pdfs"               # PDFs downloaded from Mendeley
DB_PATH = DATA_DIR / "biblioteca.sqlite"  # metadata + extracted text
TOKEN_PATH = DATA_DIR / "token.json"      # Mendeley login (so we don't log in every time)

API = "https://api.mendeley.com"
REDIRECT_PORT = 8585
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"


class ConfigError(Exception):
    """Configuration problem. The message is shown to the user (in Portuguese)."""


def load_credentials() -> tuple[str, str]:
    """Read the Mendeley app Client ID and Secret from .env."""
    load_dotenv(PROJECT_DIR / ".env")
    client_id = os.getenv("MENDELEY_CLIENT_ID")
    client_secret = os.getenv("MENDELEY_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise ConfigError("Preencha MENDELEY_CLIENT_ID e MENDELEY_CLIENT_SECRET no arquivo .env")
    return client_id, client_secret
