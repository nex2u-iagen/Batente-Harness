# Harness Base PME

> Plataforma multi-tenant de agentes no-code.

## Padrões de código e CI/CD

Obrigatório para toda alteração:

- `docs/standards/python.md` — coesão, acoplamento, OO, Python, ecossistema de agentes
- `docs/standards/cicd.md` — gates de PR, pipeline, branches, segredos
- Gates locais: `ruff check .` e `python -m pytest -q` (escopo do PR)

Agentes/comandos/skills globais do opencode: `~/.config/opencode/` (persona, `/revisar`, `/arquitetura-ia`, `/refatorar`, skills `python-oo`, `rag-patterns`, `mcp-patterns`, `cicd-python`).

## Produção, operação e qualidade (features 008, fases 6-7)

Implementado e coberto por teste/gate — ao mexer em qualquer item, preserve a garantia:

| Item | Onde | Garantia |
|------|------|----------|
| Healthcheck com versão | `harness_base_pme/views.py` | `GET /health/` → 200 com `status`/`versao`; Docker e Compose consultam |
| Estáticos em produção | `harness_base_pme/settings/base.py` | WhiteNoise + `STATIC_ROOT`; sem collectstatic mascarado no Dockerfile |
| Migrations antes do tráfego | `docker-compose.yml` | serviço one-shot `migrate`; app/celery com `service_completed_successfully` |
| Agendamentos | `docker-compose.yml` | serviço `celery-beat` (sem ele, nada do `CELERY_BEAT_SCHEDULE` roda) |
| Config insegura derruba o boot | `harness_base_pme/settings/_producao.py` | chave/hosts/banco/SQLite/senha trivial → `ImproperlyConfigured` |
| Segredo de tenant | `billing_byok/services/vault.py` | `VAULT_MODE` desconhecido falha alto; mock recusado fora de `DEBUG` |
| Isolamento de rede | `docker-compose.yml` | só o app publica porta; dados em rede `backend` sem egress |
| Estado runtime fora do Git/imagem | `.gitignore`, `.dockerignore` | `data/` (checkpointer, EpochDB embarcado, sandbox, beat) ignorado nos dois |
| Sandbox de arquivos (permissão bind mount) | `docker-compose.yml` (`init-data`), `harness_base_pme/tests/test_deploy_compose.py` | one-shot `user: "0:0"` faz `mkdir -p` + `chown -R harness:harness` apenas em `/app/data/sandbox` e `/app/data/locks`; `app/celery/celery-beat/migrate` dependem de `service_completed_successfully`; app continua non-root |
| Artefatos de sessão (download seguro) | `agente_runtime/models.py` (`SessionArtifact`), `ferramentas/caminhos.py`, `ferramentas/tools_builtin.py`, `interface_no_code/views/sessao.py` | tools de escrita com `@com_caminhos` e `file_skill_office` registram artefato best-effort na sandbox; chat e relatório exibem para download; download exige autenticação, acesso à sessão, tenant correspondente e caminho `is_relative_to` na raiz da sandbox; relatório preenche “Passos” por fallback de `trace_events` quando não há `SessionStep` |
| Retenção por tenant | `observabilidade/compliance.py` | `limpar_retidos(tenant_id, ...)` obrigatório; 7 tabelas (incl. `SessionIO`/`session_io`); `dry_run` |
| Observabilidade | `observabilidade/apps.py` | `ready()` instrumenta OTEL; span sem prompt/resposta |
| CI | `.github/workflows/ci.yml` | jobs `lint` (+ratchet), `deploy` (compose/Dockerfile), `test` (check/migrations/pytest) |
| Dívida de lint | `scripts/lint_ratchet.py` | `E,F,W,B,UP,I` pode cair, nunca subir (`--update` só no PR que reduz) |
| E2E e isolamento | `interface_no_code/tests/test_e2e_chat.py`, `test_isolamento.py` | caminho completo + vazamento probado como falha |
| Release | `scripts/smoke_release.sh` | build → migrate → health → estáticos → chat autenticado (fora do PR) |
| Backup/upgrade | `docs/operacao.md` | pg_dump, restore verificado, rollback por tag, retenção pós-upgrade |
| Política de IA: canvas único | `interface_no_code/views_ia.py`, `politica_ia/canvas.html` | `/politica-ia/` em 10 seções; GET não cria rascunho; erros por seção (`#ancora`); fluxo antigo redireciona |
| Política de IA: gate de publicação | `interface_no_code/middleware.py` (`PoliticaIAGateMiddleware`) | sem política `ativo=True` no tenant, toda rota autenticada → `/politica-ia/` (política é a página inicial); publicar libera e cai na home; fora do gate: sem tenant, anônimos, login/logout/health/static/media/admin |
| Política de IA: enforcement | `agente_runtime/grafo/politica_guardrails.py` | fail-closed no `AgenteNode` (provedor), `FerramentaNode` (tool), `bridge.delegar_tarefa` (A2A), `plugin/views.py` (6 pts) e `skills/views.py` (5 pts); sem política ativa ⇒ tudo bloqueado; `politica_ia` **declarada** em `EstadoReact` (o LangGraph descarta chaves não declaradas) |

Dívidas conhecidas (não "resolva" sem ação própria): nenhuma pendente de RAG.
Resolvidas nesta ramificação: EpochDB como banco único do RAG (**feature 009
concluída** — `chromadb`+pgvector+Neo4j removidos de código, dependências,
compose, settings, UI e testes; serviço `epochdb` na mesma imagem do app),
vault HashiCorp (`VaultHashicorp` KV v2 em `billing_byok/services/vault.py`),
`interface_no_code/views.py` removido, `ruff format --check` cobre `scripts/`+raiz (CI),
`traceability_matrix.md` sincronizado 502/502 com `--sync`/`--inject` e validação que **falha**
para arquivo fora da matriz.
**Rodada Política de IA (16/11/2026):** canvas único + enforcement fail-closed e 12 correções
de bug (schema `EstadoReact`, fallback do roteador, vault fail-high, seed de superuser por
teste, regex de anonimização, aviso de IA não conectada etc.) — detalhes em
`docs/politica-ia-canvas-e-enforcement.md`.

## Feature 003: Motor de Agentes

**Status:** 003 em standby (ações em aberto) · feature **008-alta-coesao-baixo-acoplamento concluída** (hardening de produção + correções 2.0 — 36/36 em `docs/melhorias-e-correcoes-2.0.md`; ciclo Reversa fechado em 2026-10-02: DoD 9/9, 136/136 arquivos de teste verdes, 1385 testes)
**Testes:** pytest (escopo PR) · gates `ruff check` + `ruff format --check`
**Migrations:** `makemigrations --check` limpo (incl. `rag/0007_alter_tenantragconfig_modelo_embeddings`)
**RAG local:** `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres` (overlay de dev) para o banco Django; testes de `rag/` rodam no EpochDB embarcado (sem serviço externo)

### Apps

- `agente_runtime/` — Grafo de execucao, sessions, especificacao
- `billing_byok/` — Provedores LLM (17), BYOK, billing
- `ferramentas/` — MCP, ToolBus, RestToolConfig, MCP Presets
- `interface_no_code/` — UI no-code, designer, wizard, configuracoes
- `agent_designer/` — Telas de agendamento/auditoria/chat-teste
- `multi_tenant/` — Tenant, Department, Employee, GovernanceLevel
- `skills/` — Skills reutilizaveis, analyzer, creator, bundles
- `contexto/` — Pipeline e compactacao de contexto
- `memoria/` — Memoria de sessao/agente
- `rag/` — Recuperacao hibrida (vetor + grafo)
- `mcp_hub/`, `a2a_hub/` — Bridges MCP e A2A
- `permissoes/`, `verificacao/`, `super_admin/`, `plugin/` — Governance e plugins
- `auditoria/` — Dashboard de auditoria, timeline, grafo, score de conformidade (LGPD + PL 2338)
- `observabilidade/` — Metricas, compliance (anonimizacao/retencao), evals, classificacao de risco

### Fase 7 — Melhorias do Sistema

| Modulo | Acoes | Status |
|--------|-------|--------|
| 7.1 LLM Providers | T046-T050 | 16 provedores BYOK + 3 de plataforma (`billing_byok/services/roteador.py`) |
| 7.2 GovernanceLevel | T051-T055 | FK Employee + papéis derivados (`multi_tenant/papeis.py`) |
| 7.3 MCP Presets | T056-T061 | 60 presets em `mcp_hub/presets/` (incl. verticais BR) |
| 7.4 Tools REST | T062-T067 | CRUD + teste, 7 testes |
| 7.5 Wizard Agente | T068-T073 | 4 etapas (`interface_no_code/tests/test_wizard.py`) |
| 7.6 Skills Invisiveis | T074-T079 | Wizard creator (`skills/tests/test_analyzer.py`) |
| 7.7 Configuracoes | T080-T084 | Pagina consolidada (`interface_no_code/tests/test_configuracoes.py`) |
| 7.8 UX Melhorias | T091-T098 | Chat, Dashboard, Governanca, MCP |
| 7.9 Chat Profissional | T099-T105 | Retry, RAG, Logs, Input fluido |

### Fase 7.9 — Chat Profissional (Detalhes)

| Componente | Melhoria | Arquivos |
|------------|----------|----------|
| Chat Input | Input fluido estilo opencode, Enter envia, Shift+Enter nova linha | `chat_agente.html` |
| Chat Polling | Polling 2s com barra de processamento animada | `chat_agente.html` |
| Chat Markdown | Renderer customizado, strip de system prompt, CSS limpo | `chat_agente.html` |
| Chat Retry | Botao "Tentar Novamente" quando sessao falha | `views.py:514-545`, `urls.py:20` |
| Chat Erro | Mensagem amigavel para erros transitorios | `chat_agente.html:206-230` |
| Sessao Async | `transaction.on_commit` para redirect imediato | `views.py:448,506` |
| System Prompt | Filtrado do chat (nao aparece ao usuario) | `react_loop.py:683`, `views.py:468` |
| RAG Conectado | Contexto vetorial injetado no system message | `react_loop.py:420-435` |
| Retry LLM | 3 tentativas com backoff para erros 503/429/500 | `react_loop.py:74-118` |
| Gatekeeper | Simplificado: so verifica tenant ativo | `gatekeeper.py:32-47` |

### Fase 8 — Chat Profissional: Trace Completo + Sanfona + Auditoria

| Modulo | Acoes | Status |
|--------|-------|--------|
| 8.1 System Prompt Limpo | T122 | Remover agendamentos do system prompt |
| 8.2 live_status no Grafo | T106-T111 | Steps de cada etapa do ciclo react |
| 8.3 Steps de Trace | T116-T121 | RAG, LLM, Tool, Gate, serializacao |
| 8.4 Endpoint AJAX | T108 | `/chat/<id>/ajax/` para polling JSON |
| 8.5 Frontend Sanfona | T109-T110 | Polling JSON + accordion por mensagem |
| 8.6 Formatacao | T112-T115 | highlight.js, CSS, botao copiar |
| 8.7 Logs Celery | T120 | Inicio/fim com duracao |

### Fase 8 — Trace Completo (Detalhes)

| Componente | Descricao | Arquivos |
|------------|-----------|----------|
| live_status | Campo no state_data com steps de cada etapa do ciclo react | `react_loop.py` |
| Steps de Input | Registro do input do usuario | `react_loop.py` |
| Steps de Guardrail Pre | Gatekeeper, observador_custo, tool_allowlist | `react_loop.py` |
| Steps de RAG | Recuperacao de contexto com duracao e chars | `react_loop.py` |
| Steps de Prompt Assembly | Secoes do system prompt montadas | `react_loop.py` |
| Steps de LLM | Modelo, duracao, tokens, tool_calls, thinking | `react_loop.py` |
| Steps de Tool | Nome, args, duracao, resultado | `react_loop.py` |
| Steps de Gate | Aprovacao/rejeicao de tools mutaveis | `react_loop.py` |
| Steps de Guardrail Post | Verificacao de artifacto, validacao de requisitos | `react_loop.py` |
| Steps de Output | Preview da resposta final | `react_loop.py` |
| Sanfona | Accordion `<details>` por mensagem do assistente | `chat_agente.html` |
| Endpoint AJAX | JSON com live_status para polling | `views.py`, `urls.py` |
| Polling JSON | JS busca JSON em vez de HTML completo | `chat_agente.html` |

### Fase 7.8 — Melhorias de UX (Detalhes)

| Componente | Melhoria | Arquivos |
|------------|----------|----------|
| Chat | Campo assunto, session ID, markdown, polling | `chat_agente.html`, `views.py:413-505` |
| Dashboard | Tokens por modelo, 6 KPIs, 10 atividades | `home.html`, `views.py:169-365` |
| Governanca | Caixa explicativa, niveis UX | `governanca/*.html`, `views_governanca.py` |
| MCP | Campo pesquisa proporcional | `mcp_lista.html` |
| Painel | Correcao erro Sum | `views_painel.py` |

### Logs — Sistema de Acompanhamento

#### Formato Legivel (Desenvolvimento)

O sistema de logs usa cores ANSI e icones para facilitar a leitura:

| Icone | Categoria | Cor |
|-------|-----------|-----|
| 🤖 | LLM / Agente | Ciano |
| 🔧 | Ferramentas | Amarelo |
| 📁 | Sessoes | Ciano |
| 🌐 | HTTP | Cinza |
| 🧪 | Celery | Magenta |
| ❌ | Erros | Vermelho |

#### Exemplos de Logs

```bash
# Inicio de sessao
18:09:08 🔧 [tools] Agente 'Analista de Recrutamento' | 12 ferramentas carregadas

# Chamada LLM bem-sucedida
18:09:11 🤖 [S:59f6b430] LLM ok | turno=1 | 3520ms | 2100+890 tokens | custo=$0.0210 | tools=True

# Erro transitorio com retry
18:09:15 🤖 [S:59f6b430] LLM erro transitorio (tentativa 1/3): 503... | retry em 1s

# Fim de sessao
18:09:20 📁 [S:59f6b430] Sessao finalizada: status=RUNNING turno=2

# HTTP compacto
18:09:11 🌐 GET /chat/... 200
18:09:12 🌐 POST /chat/... 302
```

#### Legenda de Status

| Status | Significado |
|--------|-------------|
| `RUNNING` | Sessao em execucao (agente processando) |
| `COMPLETED` | Sessao finalizada com sucesso |
| `FAILED` | Sessao falhou (erro de LLM ou timeout) |
| `WAITING_FOR_APPROVAL` | Aguardando aprovacao humana (tool mutavel) |

#### Legenda de Erros LLM

| Erro | Significado | Acao |
|------|-------------|------|
| `503 UNAVAILABLE` | Modelo sob demanda | Retry automatico (3x) |
| `429 RATE_LIMITED` | Limite de taxa | Retry com backoff |
| `400 INVALID_ARGUMENT` | Erro de formato | Verificar tool calls |
| `timeout` | Tempo esgotado | Retry automatico |

#### Configuracao (dev.py)

```python
LOGGING = {
    "formatters": {
        "readable": {"()": ReadableFormatter},  # Cores + icones
        "json": {"()": JSONFormatter},  # Para auditoria
    },
    "loggers": {
        "httpx": {"level": "WARNING"},  # Reduzir ruido HTTP
        "django.server": {"level": "WARNING"},
        "celery.app.trace": {"level": "WARNING"},
    },
}
```

### Arquivos Principais

- `_reversa_forward/003-motor-de-agentes/actions.md` — 90 acoes
- `_reversa_sdd/sdd/` — 9 specs SDD
- `_reversa_sdd/prd.md` — PRD greenfield anchor
- `_reversa_sdd/prd/prd-harness-base-v2.md` — PRD completo (atualizado Fase 7.9)

### Comandos Uteis

```bash
# Testes
python -m pytest agente_runtime/tests/ auditoria/tests/ observabilidade/tests/ interface_no_code/tests/ --tb=short

# Migrations
python manage.py makemigrations
python manage.py migrate

# Conformidade LGPD + PL 2338 (agendar diariamente)
& ".venv\Scripts\python.exe" manage.py compliance_run

# Runserver
python manage.py runserver 127.0.0.1:8000

# Ver logs em tempo real
tail -f logs/harness.log
```

### Credenciais

- Login: `demo` / `admin123` (Super Admin)
- Tenant: "Empresa Demo" (sem chave LLM)
- Servidor: `127.0.0.1:8000`


## Política de edição do legado (Reversa)

Antes de criar, modificar ou apagar qualquer arquivo fora das pastas próprias do Reversa, leia `.reversa/reversa-config.json` e obedeça ao resultado:

- Arquivo ausente, JSON inválido ou campo com tipo errado: trate como `allowLegacyEdits: false` (falha segura, nenhuma escrita fora das pastas do Reversa).
- `allowLegacyEdits: false`: recuse a escrita, informando o caminho recusado, o estado atual da config e o que o usuário deve editar para liberar.
- `allowLegacyEdits: true` com `allowedPaths` não vazio: escreva apenas em caminhos que casem com algum glob da lista (globs relativos à raiz do projeto, com `/`, suportando `*` e `**`).
- `allowLegacyEdits: true` com `allowedPaths` vazio ou ausente: projeto liberado; avise uma vez por sessão que a liberação é irrestrita.

Nunca crie nem edite `.reversa/reversa-config.json` por iniciativa própria: pedido na conversa não é liberação implícita, alterações nesse arquivo são ato exclusivo do usuário.


# harness-pme — Pasta de criação de slides (Mira)

Esta pasta é uma instalação do **Mira**: agentes e templates para criar apresentações HTML animadas com D3.js. Trate Eli pelo nome e interaja em pt-br.

## Regras para o agente

1. **Fontes vinculadas**: o conteúdo das apresentações vem das fontes listadas em `mira.config.json` (`sources[]`). Leia das fontes, mas NUNCA crie, edite ou apague arquivos dentro delas. Todo output vai para `decks/`.
2. **Pipeline**: para criar slides, siga a ordem: `/mira-extract` → `/mira-planner` → `/mira-copywriter` → `/mira-builder` + `/mira-animator` → `/mira-validator`.
3. **Regra zero de animação**: toda animação ENTRA com coreografia e DEPOIS continua em loop interno perpétuo. Animação estática é proibida.
4. **Tema**: o tema padrão deste projeto é `mira-dark`. Use SEMPRE as CSS variables do tema (`var(--mira-primary)` etc.) — nunca cores hardcoded. Temas em `mira-templates/themes/`.
5. **Idioma**: siga `_shared/idioma.md` — todo texto visível em português brasileiro com acentuação 100% correta.
6. **Templates**: blueprints de slides em `mira-templates/slides/`, decks completos em `mira-templates/decks/`, cards atômicos em `mira-builder/templates/` (dentro das skills).

## Início da sessão

No PRIMEIRO turno da sessão, rode `node .mira/bin/version-notice.js` uma vez (é instantâneo, não bloqueia). Se ele imprimir uma linha `[MIRA] Atualização disponível...`, siga a instrução: avise o usuário em uma linha e pergunte se ele quer que você atualize com `npx mira-animator update`. Só atualize se ele confirmar; se recusar, não insista.

## Estrutura de cada deck

A raiz contém somente o HTML final, launchers aplicáveis, `roteiro.md` nos decks de gravação e a pasta obrigatória `references/`. Arquivos de apoio ficam em `mira/`; imagens, fontes e bibliotecas ficam em `assets/`.

## Estrutura

```
mira.config.json     fontes vinculadas, tema padrão, decks criados
decks/               apresentações geradas (uma pasta por deck)
mira-templates/      themes, slides e decks de referência
.mira/               estado da instalação (não editar manualmente)
```
