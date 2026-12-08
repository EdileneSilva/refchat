# RefChat (nome provisório)

Converse com a sua biblioteca do Mendeley usando IA, com respostas baseadas apenas nos seus
artigos e sempre com a citação.

> 🚧 Em desenvolvimento: fase 0 (teste da API do Mendeley). Veja o plano em `CLAUDE.md`.

## Rodando a fase 0 (Windows)

1. Instale o Python 3.11+ em https://www.python.org (marque **"Add Python to PATH"**).
2. Registre um app em https://dev.mendeley.com/myapps.html:
   - fluxo: **Authorization code**
   - redirect URL: `http://localhost:8585/callback`
   - anote o **Client ID** e o **Client Secret** (o secret não aparece de novo!)
3. Na pasta do projeto, abra o terminal e rode:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```
4. Abra o `.env` e preencha o Client ID e o Client Secret.
5. Rode:
   ```
   python fase0_teste_mendeley.py
   ```
6. Faça o login no navegador que abrir e veja o resultado no terminal.
   Os arquivos gerados ficam em `dados\teste\`.
