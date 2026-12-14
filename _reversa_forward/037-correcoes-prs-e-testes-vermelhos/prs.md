# Análise dos PRs abertos (14/12/2026)

> Feature 037 · leitura de branch, diff, CI e código de `main`.

## Panorama

| PR | Base | Commits à frente de `main` | Atrás de `main` | CI | Veredito |
|----|------|----------------------------|-----------------|----|----------|
| **#38** `fix/p0-sandbox-output-guardrail` | `main` | 2 | 0 | ✅ 4 jobs verdes | **Mergear** |
| **#3** `docs/piloto-readiness` | `main` | 1 | 113 | — (nunca rodou) | Rebase + 2 ajustes |
| **#2** `fix/chat-object-object` | `dev` | 1 | 113 | — | **Fechar** (superado) |
| **#4** `fix/sandbox-artefatos-relatorio` | `dev` | 2 | 113 | — | **Fechar** (superado) |

`origin/dev` está **113 commits atrás** de `main`. PRs com base `dev` carregam
um diff aparente de milhares de linhas que, na prática, **reverteriam** 113
commits de `main` nos mesmos arquivos se mergeados como estão.

## #38 — P0 de segurança (mergear)

- Sandbox fail-closed (#9), output filter no blueprint padrão (#24/#37) e
  guardrail de entrada na estreia (#19/#6), com 17 arquivos e 138 testes.
- CI: `Ruff lint + format`, `Testes pytest`, `Deploy (compose e imagem)` e
  `Evals offline de memória` **verdes**.
- Sem review threads abertas; sem migration; rollback = revert.
- **Ação:** mergear primeiro (é o P0). Nada neste PR depende dos demais.

## #3 — docs de prontidão para piloto (rebase)

Conteúdo: `README`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG`, templates de
issue/PR, `docs/governanca/gestao-branches.md`, ajustes em `docs/setup-leigo/*`,
`.gitignore`, `scripts/setup_leigo.sh`, `scripts/iniciar.bat`.

**Pontos bons**
- `.gitignore` endurece: `data/` inteiro, `*.sqlite3*`, `staticfiles/`,
  `media/`, `celerybeat-schedule*`, `backups/`, `.env.*.bak`.
- Sem segredo real no diff (só nomes de variáveis e placeholders).

**Riscos a corrigir antes do merge**
1. `scripts/setup_leigo.sh` imprime o segredo gerado no terminal
   (`echo "→ Gerado automaticamente: $_secret"`). Segredo não deve ir para
   stdout/histórico.
2. Documentação usa `DJANGO_SUPERUSER_PASSWORD=admin123` como exemplo; em
   produção precisa ser senha forte/aleatória.
3. 113 commits atrás: precisa `rebase` em `main` para o CI rodar e para não
   reverter README/docs que evoluíram.
- **Ação:** rebase, remover o `echo` do segredo, trocar o exemplo de senha e
  abrir push para disparar o CI.

## #2 — normalização de conteúdo do chat (fechar)

- 1 commit sobre `dev` antigo; diff aparente de +2114/−675 em 4 arquivos.
- O conteúdo útil **já está em `main`**: `_texto_conteudo()` idêntico em
  `agente_runtime/grafo/react_loop_helpers.py` (linha 284), uso em
  `interface_no_code/views/chat.py` (linha 257) e render defensivo com
  `marked` + `DOMPurify` em `chat_agente.html`.
- Mergear como está sobrescreveria 113 commits nesses arquivos (incluindo o
  output filter do #37/#38).
- **Ação:** fechar como *superseded* por #37/#38. Se sobrar algum caso de
  `[object Object]`, abrir issue com reprodução e corrigir em PR novo sobre
  `main`.

## #4 — artefatos de sessão/sandbox (fechar, portar 1 teste)

- 2 commits sobre `dev` antigo; inclui `gunicorn`, que **já está** em
  `pyproject.toml`/`uv.lock` de `main`.
- `ferramentas/caminhos.py`, `docs/seguranca-sandbox-e-artefatos.md` e
  `interface_no_code/tests/test_session_artifact_download.py` **já existem em
  `main`**; `views/sessao.py` de `main` já tem escopo tenant/sessão e
  `is_relative_to` (linha 201).
- Único item não presente: `ferramentas/tests/test_session_artifacts_seguranca.py`
  (141 linhas) — cobre registro de artefato apenas em escrita bem-sucedida,
  dedupe e não-registro em erro.
- **Ação:** fechar como *superseded*; se Eli quiser, portar apenas esse teste
  em PR próprio (é o único ganho real).

## Ordem recomendada

1. Mergear **#38** (P0, CI verde).
2. Mergear este PR 037 (dívida de testes + 2 bugs de produção + docs).
3. Rebase/ajustes em **#3** e merge.
4. Fechar **#2** e **#4** com comentário apontando o que os substitui.
