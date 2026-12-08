# RefChat (nome provisório)

Converse com a sua biblioteca do Mendeley usando IA, com respostas baseadas apenas nos seus
artigos e sempre com a citação.

> 🚧 Em desenvolvimento: fase 1 (sincronização da biblioteca). Veja o plano em `CLAUDE.md`.

## Rodando a fase 0

1. Python 3.11+ (no Linux normalmente já vem instalado; confira com `python3 --version`).
2. Registre um app em https://dev.mendeley.com/myapps.html:
   - fluxo: **Authorization code**
   - redirect URL: `http://localhost:8585/callback`
   - anote o **Client ID** e o **Client Secret** (o secret não aparece de novo!)
3. Na pasta do projeto, abra o terminal e rode:
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   ```
4. Abra o `.env` e preencha o Client ID e o Client Secret.
5. Rode:
   ```
   python fase0_teste_mendeley.py
   ```
6. Faça o login no navegador que abrir e veja o resultado no terminal.
   Os arquivos gerados ficam em `dados/teste/`.

## Rodando a fase 1 (sincronização)

Se você já rodou a fase 0, atualize as dependências (o PyMuPDF é novo):
```
source .venv/bin/activate
pip install -r requirements.txt
```

Sincronizar só com o Mendeley:
```
python fase1_sincronizar.py
```

Sincronizar também uma pasta do computador com PDFs (a pasta fica salva para as próximas vezes):
```
python fase1_sincronizar.py --pasta ~/Documentos/Artigos
```

- O login é pedido só na primeira vez (fica salvo em `dados/token.json`).
  Para entrar com outra conta: `python fase1_sincronizar.py --novo-login`.
- Rodar de novo baixa e lê apenas os PDFs novos.
- Se interromper (Ctrl+C), nada se perde: rode de novo para continuar.
- Resultados em `dados/`: `biblioteca.sqlite` (referências e texto), `pdfs/`,
  `referencias_sem_pdf.csv` e `pdfs_sem_referencia.csv`.

> **No Windows** os comandos mudam um pouco: `python` em vez de `python3`,
> `.venv\Scripts\activate` em vez de `source .venv/bin/activate` e `copy` em vez de `cp`.
