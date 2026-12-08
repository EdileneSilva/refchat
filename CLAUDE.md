# RefChat (nome provisório)

App desktop que conecta a biblioteca do **Mendeley Reference Manager** a uma IA, para o
pesquisador conversar com as próprias referências: tirar dúvidas, encontrar suporte para
afirmações, comparar artigos e rascunhar a discussão. A IA responde **somente** com base na
biblioteca do usuário e sempre cita a fonte (Autor, ano, página).

## Público-alvo

Cientistas **não programadores**: mestrandos, doutorandos e pesquisadores.
- Nada de terminal, `pip` ou arquivo de configuração para o usuário final.
- Instalação com dois cliques (`.exe` no Windows, `.app` no Mac).
- Mensagens de erro em linguagem humana, em português.

## Decisões tomadas

| Tema | Decisão | Motivo |
|---|---|---|
| Onde roda | **App local** (desktop) | PDFs ficam no PC do usuário; sem servidor, login ou custo de infraestrutura |
| IA | **LLM na nuvem via API** (Claude e/ou OpenAI), com o usuário colando a própria chave | Qualidade de resposta; "offline" significa apenas "só usa a base do usuário" |
| Embeddings | **Locais** com `fastembed` (leve, sem GPU nem PyTorch); modelo multilíngue (PT + EN) | Indexar 2.000 artigos sem custo |
| Banco vetorial | ChromaDB ou LanceDB (arquivo local) + SQLite para metadados | Sem servidor |
| Interface | **Flet** (Python, gera app desktop nativo) | Fácil de empacotar; o Streamlit é ruim para distribuir |
| Fonte das referências | **API oficial do Mendeley** (OAuth, fluxo *Authorization code*) | O Reference Manager não tem banco local |
| PDFs sem cópia na nuvem | Usuário aponta uma pasta local; casamento por DOI ou título | Mendeley limita a 2 GB, então muitos PDFs não estão na nuvem |
| Registro do app no Mendeley | **Um app registrado pelo desenvolvedor**, embutido no programa | O usuário final só clica em "Entrar com Mendeley" |
| Limite de escala | até ~2.000 referências por usuário | |
| Linguagem | Python | |

## Fatos sobre a API do Mendeley (verificados em 12/2026)

- Registro gratuito em https://dev.mendeley.com/myapps.html; escolher *Authorization code*.
  Redirect: `http://localhost:8585/callback`.
- OAuth: `https://api.mendeley.com/oauth/authorize` e `https://api.mendeley.com/oauth/token`.
- `GET /documents` (paginação pelo header `Link`, `rel="next"`, limit máx. 500).
- `GET /files` lista os arquivos (cada um com `document_id`); `GET /files/{id}` redireciona
  para o download.
- Rate limit por usuário: sincronizar com calma e mostrar progresso.
- Referência de implementação: projeto `mendeley-mcp` (github.com/pallaprolus/mendeley-mcp).
- O campo `filehash` de `/files` **não** é o SHA-1 (nem MD5/SHA-256) do PDF baixado: não serve para
  comparar com arquivos locais. Campos vazios (ex.: `authors`) vêm **ausentes** no JSON.
- PDFs escaneados não têm texto: precisam de OCR (fora do MVP; só avisar o usuário).

## Roadmap

- [x] **Fase 0**: testar a API (login, listar referências, contar quantas têm PDF, baixar 1 PDF).
      Script: `fase0_teste_mendeley.py`. Concluída em 08/12/2026.
- [ ] **Fase 1**: sincronização completa (metadados + PDFs) com atualização incremental; extrair texto (PyMuPDF). ← **ESTAMOS AQUI**
- [ ] **Fase 2**: dividir em trechos, gerar embeddings, salvar no banco vetorial, busca pelo terminal.
- [ ] **Fase 3**: ligar no LLM; respostas com citação (Autor, ano, p. X) e trecho original.
- [ ] **Fase 4**: interface Flet (assistente de primeiro uso, chat, botão de atualizar).
- [ ] **Fase 5**: funções de escrita (suporte para uma frase, matriz de literatura, rascunho de discussão).
- [ ] **Fase 6**: empacotar e distribuir (Windows primeiro, depois Mac).

## Estrutura do código

- `refchat/`: pacote principal. `config.py` (caminhos), `auth.py` (login OAuth + token salvo em
  `dados/token.json`, com refresh), `mendeley.py` (API: paginação, 401/429, download),
  `database.py` (SQLite em `dados/biblioteca.sqlite`), `pdf_text.py` (PyMuPDF, texto por página),
  `matching.py` (PDF local → referência por DOI ou título), `sync.py` (sincronização + relatório).
- Cada PDF é identificado pelo SHA-1 do conteúdo, calculado por nós; `mendeley_files` liga cada
  arquivo do Mendeley (file id) ao SHA-1 (duplicatas de referência podem dividir um PDF). Tabela `pages` guarda
  o texto com o número da página (base para as citações). Status do PDF: `ok`, `scanned`, `error`.
- `PRAGMA user_version` = versão do esquema; se mudar, o banco é recriado (mantém `settings`).
- Scripts das fases na raiz: `fase0_teste_mendeley.py`, `fase1_sincronizar.py`.

## Convenções

- Código e comentários podem ser em inglês ou português; **textos para o usuário sempre em português**.
- Segredos (Client ID/Secret, chaves de API) ficam em `.env`, nunca no git.
- Dados do usuário (PDFs, índices, tokens) ficam em `dados/`, que fica fora do git.
- O desenvolvedor é iniciante. **Desenvolve no Linux**; o Windows fica para testar o app
  (um teste rápido ao fim da Fase 4 e o teste completo na Fase 6). Instruções de uso no dia a dia:
  comandos de Linux. O código continua compatível com Windows (usar `pathlib`, `encoding="utf-8"`
  ao abrir arquivos, nada de comandos só de Linux dentro do programa).
- Testar sempre com uma biblioteca pequena (~20 artigos) antes de escalar.
