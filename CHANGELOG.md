# Changelog

Todas as mudanças relevantes deste projeto devem ser registradas aqui.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto adota versionamento semântico quando aplicável.

## [Unreleased]

## [1.2.0] - 2026-12-12

Consolidação de segurança e processo. As versões seguintes incrementam o patch em 1
(`1.2.1`, `1.2.2`, …), uma por correção, com o que foi tratado descrito na entrada.

### Security
- **#11**: chave Fernet derivada com PBKDF2-HMAC-SHA256 (480.000 iterações, salt fixo)
  e cache invalidado quando `SECRET_KEY` muda (`billing_byok/services/criptografia.py`).
- **#10**: `CACHES` exige backend compartilhado fora de `DEBUG`; LocMem recusado em
  produção (`harness_base_pme/settings/`).
- **#12** (parcial): retenção/compliance escopada por `tenant_id` e testes de acesso
  cross-tenant no chat (view, AJAX e relatório). O webhook de agendamento segue pendente.

### Added
- `docs/processo-correcoes.md`: os 6 portões de uma correção (issue, prova vermelho→verde,
  correção mínima, gates, PR/CI, merge), severidade com prazo, checklist de contribuição
  externa e versionamento.
- `docs/release-1.2.0.md`: notas do release.
- Testes de segurança: `billing_byok/tests/test_criptografia_pbkdf2.py`,
  `harness_base_pme/tests/test_settings_cache.py`,
  `interface_no_code/tests/test_chat_isolamento_tenant.py`,
  `multi_tenant/tests/test_plan_status.py`.
- Documentação de piloto público: `SECURITY.md`, `CONTRIBUTING.md`, templates de issue/PR.
- **Ratchet de testes**: `scripts/pytest_ratchet.py` + `scripts/pytest-baseline.txt`
  congelam a dívida de testes legados (40 casos) e derrubam o PR quando surge falha
  nova; corrigir uma dívida reduz a lista. Documentado em `docs/divida-testes-legados.md`.
- CI: o job de testes passa a rodar a suíte completa no Postgres do serviço
  (`DATABASE_URL` explícito) e o gate é o ratchet, não mais um pytest que rodava em
  SQLite por default.
- README principal atualizado para release/piloto (arquitetura, módulos, setup, governança, avisos).
- EpochDB atualizado de `1.11.2` para `1.14.2` com novas funcionalidades de memória:
  - Wildcard `*` / `all` para consulta agregada em todos os namespaces de um tenant
  - Namespaces aninhados (`tenant/departamento/setor`) com scoped API keys para isolamento RBAC granular
  - Adaptive Query (`/adaptive_query`) com roteamento automático de estratégia de busca (vetorial, grafo, BM25, híbrido)
  - Precisão-first retrieval com `MAX_QUERY_K=50`, decomposição de query e cold-tier BM25
  - Novos parâmetros de query: `expand_hops`, `cold_search_mode`, `context_window`
  - Model pooling para eliminação de carregamento duplicado de embedder/extractor (~600MB por tenant)

### Changed
- Fluxo de branches passa a ser **trunk-based**: `feat/`, `fix/`, `hotfix/` e `docs/`
  nascem da `main` e voltam para ela; `dev` fica como legado.
- Versão sincronizada em `pyproject.toml`, `uv.lock`, `.env.example`, `.env.producao`,
  `Dockerfile` e no fallback de `settings`; a interface passa a exibir `HARNESS_VERSION`
  ou, na ausência, a versão lida do `pyproject.toml` (fonte única). As imagens Docker
  seguem `harness-base-pme:${HARNESS_VERSION:-latest}` no Compose.
- `scripts/setup_leigo.sh`: aviso final de produção corrigido para exigir `SANDBOX_PROVIDER` efêmero seguro (não vazio/docker).
- `docs/setup-leigo/*`: ajustes de consistência para modo full Docker, portas/rede interna e fluxo de migração.
- `docs/rag/README.md`: versão atualizada para 1.2 com documentação de wildcard, namespaces aninhados, Adaptive Query e novos parâmetros de query.
- `memoria_agentica/README.md`: adaptador atualizado para EpochDB 1.14.2; menção a `MAX_QUERY_K=50` e novos parâmetros de query.
- `README.md`: stack técnica atualizada para EpochDB 1.14.2; nova seção "Novidades da Memória (EpochDB 1.14.2)".

### Fixed
- **#7**: `uv.lock` sincronizado com o `pyproject.toml` (`uv lock --check` limpo).
- `test_versao_esta_documentada_no_env_example` voltou ao verde: `.env.example` estava em
  `0.2.15` enquanto o projeto já estava em `1.1.0`.
- Rastreabilidade: 5 arquivos de teste remapeados (717 → 722) e hashes de `context_processors.py`
  e `settings/_producao.py` recalculados (`validate_traceability` verde).
- Correções de renderização do chat: normalização defensiva de conteúdo `[object Object]` (backend + template/marked).
- `observabilidade/compliance.py`: `timedelta(dias=dias)` → `timedelta(days=dias)`; o `TypeError`
  era engolido pelo `except` e zerava o critério LGPD-Retenção do score de conformidade.
- `harness_base_pme/settings/_producao.py`: o check de `CACHES` recebe o backend por
  parâmetro (`caches`), mantendo a função pura; `prod.py` passa `settings.CACHES`. Antes
  a função lia o estado global do processo e reprovava configurações saudáveis em ambiente
  de teste.
- `.env.example`: passou a declarar `SANDBOX_BASE`, `LOCK_DIR` e
  `LANGGRAPH_CHECKPOINTER_SQLITE`, lidos pelos settings.
- `multi_tenant/tests.py` movido para `multi_tenant/tests/test_isolamento_multitenant.py`
  para não colidir com o pacote `tests/` na coleta do pytest.

## [0.2.15] - 2026-11-26

### Added
- Governança de IA, portal LGPD/compresa, observabilidade e hardening de produção (features 008/009 e trabalhos correlatos).
- EpochDB como banco único do RAG (feature 009).

### Notes
- Release em fase de piloto. Antes de uso público, validar smoke de release, backup/restore e configuração segura de produção.