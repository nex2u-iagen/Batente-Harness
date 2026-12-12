# Release 1.2.0 — Consolidação de segurança e processo

> Data: 2026-12-12 · Tipo: minor (consolidação) · Base: `main`
> Versões seguintes: `1.2.1`, `1.2.2`, … — uma por correção, patch +1, com o que foi tratado no CHANGELOG.

## Resumo

Primeiro release depois da 1.1.0. Reúne as correções de segurança acumuladas
(issues #7, #10, #11 e parte da #12), sincroniza a versão em todas as superfícies
e institui o processo formal de correção.

Este release **não** inclui a #13 (path traversal em `RaizAutorizada`), que segue
aberta e entra em release próprio.

## Segurança

### #11 — Chave Fernet derivada com PBKDF2

`billing_byok/services/criptografia.py`

- A chave de criptografia dos segredos por tenant deixa de ser hash simples do
  segredo e passa a ser derivada com **PBKDF2-HMAC-SHA256**, com salt estável e
  contagem de iterações explícita.
- Cache da chave derivada invalidado quando `SECRET_KEY` muda.
- Testes: `billing_byok/tests/test_criptografia_pbkdf2.py` (round-trip, formato
  base64 urlsafe, determinismo, invalidação de cache).

### #10 — Cache de produção endurecido

`harness_base_pme/settings/base.py`, `harness_base_pme/settings/_producao.py`

- `CACHES` passa a exigir backend compartilhado (Redis) fora de `DEBUG`; LocMem
  é recusado em produção, onde throttle e contadores de compliance precisam ser
  compartilhados entre workers.
- Testes: `harness_base_pme/tests/test_settings_cache.py`.

### #12 — Isolamento de tenant no chat e na retenção (parcial)

`observabilidade/compliance.py`, `interface_no_code/tests/test_chat_isolamento_tenant.py`,
`multi_tenant/tests/test_plan_status.py`

- Retenção/compliance escopada por `tenant_id` — nenhuma limpeza cruza tenants.
- Testes de acesso cross-tenant via view, AJAX e relatório (tenant A não lê
  sessão do tenant B).
- **Pendente:** o webhook de agendamento (`agent_designer/views_agendamento.py`)
  não está coberto por este release.

### #7 — `uv.lock` sincronizado

`pyproject.toml`, `uv.lock`

- Projeto e lock em 1.2.0; `uv lock --check` limpo.

## Processo e documentação

- `docs/processo-correcoes.md` (novo): 6 portões — issue, prova vermelho→verde,
  correção mínima, gates locais, PR/CI, merge/pós-merge. Inclui severidade com
  prazo, checklist de contribuição externa (fork + CLA) e versionamento.
- `docs/governanca/gestao-branches.md`: modelo **trunk-based** (branches curtas a
  partir da `main`), `dev` marcada como legado e seção com o **estado real** da
  proteção de branch (hoje inexistente).
- Versionamento: `1.2.0` para o pacote; a partir dela, patch sequencial (`1.2.1`, `1.2.2`, …), uma release por correção.

## Rastreabilidade (corrige gate vermelho na `main`)

O commit pendente deixava `scripts/validate_traceability.py` vermelho: cinco arquivos
de teste novos usavam identificadores de TRACE de outras features (`010`, `012`, `014`)
e dois arquivos tinham hash divergente. Este release:

- mapeia os cinco arquivos na matriz (717 → 723 entradas);
- normaliza o `# TRACE:` para o identificador `008-alta-coesao-baixo-acoplamento`;
- recalcula os hashes de `context_processors.py` e `settings/_producao.py`.

## Sincronização de versão (corrige teste vermelho na `main`)

A `main` estava com `pyproject.toml` em 1.1.0 e `.env.example` em 0.2.15 —
`test_versao_esta_documentada_no_env_example` falhava. Agora:

| Superfície | Valor |
|---|---|
| `pyproject.toml` (fonte única) | `1.2.0` |
| `uv.lock` | `1.2.0` |
| `.env.example` (`HARNESS_VERSION`) | `1.2.0` |
| `settings/base.py` (fallback) | `1.2.0` |
| Front (`site_versao`) | `HARNESS_VERSION` ou `versao_atual()` quando ausente |

## Dívida de testes legados (ratchet)

O CI passou a exercitar a suíte completa no Postgres do serviço (antes caía no
SQLite por falta de `DATABASE_URL`). Isso revelou 40 falhas históricas por
divergência entre testes antigos e comportamento endurecido — nenhuma regressão
deste release.

- `scripts/pytest_ratchet.py` + `scripts/pytest-baseline.txt` congelam os IDs
  conhecidos: falha nova bloqueia o PR; corrigir uma dívida reduz a lista.
- Inventário e plano de pagamento em `docs/divida-testes-legados.md`.

## Validação

```bash
pytest -q harness_base_pme/tests/test_versao.py \
          billing_byok/tests/test_criptografia_pbkdf2.py \
          harness_base_pme/tests/test_settings_cache.py \
          multi_tenant/tests/test_plan_status.py \
          interface_no_code/tests/test_chat_isolamento_tenant.py
ruff check .
ruff format --check
python scripts/lint_ratchet.py
uv lock --check
```

## Notas de upgrade

- Nenhuma migration nova.
- `HARNESS_VERSION` deve acompanhar a tag da imagem (`1.2.0`).
- A chave Fernet derivada muda de formato: valores cifrados com a derivação antiga
  não são decifráveis pela nova. Em ambiente com segredos já gravados, reconfigurar
  as chaves BYOK após o deploy (ou rodar a rotina de re-cifragem, se aplicável).

## Fora do escopo (fila de releases)

Uma release por correção, patch +1 a cada merge, na ordem abaixo (ajusta se alguma
travar). O número exato é atribuído na hora do release; o CHANGELOG registra o que
foi tratado.

| Ordem | Item | Trata |
|---|---|---|
| 1 | PR #28 | Dashboard `UnboundLocalError` (#23) |
| 2 | PR #26 | Regex de fórmula Excel (#21) |
| 3 | PR #27 | Throttle e `X-Forwarded-For` (#17) |
| 4 | PR #25 | Envelope de anexos do chat (#20) |
| 5 | PR #29 | Reindexação RAG por documento (#22) |
| 6 | Issue #13 | `RaizAutorizada` / path traversal |
| 7 | Issue #18 | GraphCache weakref stale |
| 8 | Issue #19 | Guardrail na estreia da sessão |
| 9 | Issue #24 | Injeção indireta via RAG |
| 10 | Issue #8 | Isolamento no runtime do grafo |
| 11 | Issue #9 | micro-VM na política |
