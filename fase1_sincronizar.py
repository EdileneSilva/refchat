"""
Phase 1 - Full synchronization of the Mendeley library.

What this script does:
  1. Logs in to Mendeley (only the first time; the login is saved in dados/token.json).
  2. Saves every reference in dados/biblioteca.sqlite.
  3. Downloads the PDFs from the Mendeley cloud to dados/pdfs/ (only the new ones).
  4. Optionally reads a local folder of PDFs and matches each one to a reference
     by DOI or title. The folder is remembered for the next runs.
  5. Extracts the text of every page with PyMuPDF.
  6. Shows a summary and saves CSV reports in dados/.

Run:
  python fase1_sincronizar.py
  python fase1_sincronizar.py --pasta ~/Documents/Articles
  python fase1_sincronizar.py --novo-login      (log in again, e.g. with another account)

Note: messages shown to the user are in Portuguese (see CLAUDE.md).
"""

import argparse
import sys
from pathlib import Path

import requests

from refchat import database as db
from refchat.auth import LoginError, TokenManager
from refchat.config import ConfigError, load_credentials
from refchat.mendeley import MendeleyClient, MendeleyError
from refchat.sync import print_report, sync_local_folder, sync_mendeley


def main():
    parser = argparse.ArgumentParser(description="Sincroniza a biblioteca do Mendeley.")
    parser.add_argument("--pasta", nargs="?", const="", help="pasta do computador com PDFs dos artigos")
    parser.add_argument("--novo-login", action="store_true", help="entrar no Mendeley de novo")
    args = parser.parse_args()

    conn = db.connect()
    try:
        folder = _choose_folder(conn, args.pasta)

        tokens = TokenManager(*load_credentials())
        if args.novo_login:
            tokens.login()
        sync_mendeley(conn, MendeleyClient(tokens))

        if folder:
            sync_local_folder(conn, folder)

        print_report(conn)
        print("\nSincronização concluída!")

    except (ConfigError, LoginError, MendeleyError) as e:
        sys.exit(f"\nERRO: {e}")
    except requests.ConnectionError:
        sys.exit("\nERRO: Sem conexão com a internet (ou o Mendeley está fora do ar). Tente de novo.")
    except KeyboardInterrupt:
        sys.exit("\nInterrompido. O que já foi baixado está salvo; rode de novo para continuar.")
    finally:
        conn.close()


def _choose_folder(conn, folder_arg: str | None) -> Path | None:
    """Use the folder given now, or the one remembered from a previous run."""
    if folder_arg == "":
        raise ConfigError(
            "Faltou dizer qual pasta. Exemplo: python fase1_sincronizar.py --pasta ~/Documentos/Artigos\n"
            '(Se o caminho tiver espaços, use aspas: --pasta "~/Meus Artigos")'
        )
    if folder_arg:
        folder = Path(folder_arg).expanduser().resolve()
        if not folder.is_dir():
            raise ConfigError(f"A pasta não existe: {folder}")
        db.set_setting(conn, "local_pdf_folder", str(folder))
        conn.commit()
        return folder

    saved = db.get_setting(conn, "local_pdf_folder")
    if saved and Path(saved).is_dir():
        return Path(saved)
    if saved:
        print(f"Aviso: a pasta de PDFs salva não existe mais ({saved}). Vou ignorá-la.\n")
    return None


if __name__ == "__main__":
    main()
