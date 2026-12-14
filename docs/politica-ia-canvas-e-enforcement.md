# Política de IA — Canvas Único + Enforcement Fail-Closed

> **Status:** concluído · **Data:** 16/11/2026 · **Escopo:** melhoria de usabilidade do
> editor de Política de IA para leigos + aplicação precisa e fail-closed das decisões da
> política em tempo de execução, com suíte de testes e gates verdes.
>
> A política em si (documento normativo injetado como system prompt) continua em
> [`governanca/politica-ia.md`](governanca/politica-ia.md). Este documento descreve a
> **interface de edição** e o **enforcement em runtime**.

---

## 1. Canvas único de Política de IA (UX para leigos)

### 1.1 O que mudou

O antigo fluxo de **10 etapas sequenciais** (uma tela por etapa, fácil de perder o
contexto e de abandonar no meio) foi substituído por **uma sola página** com navegação
por seções, linguagem simples e pré-visualização do documento gerado.

| Item | Detalhe |
|------|---------|
| URL do canvas | `GET /politica-ia/` → `interface_no_code:politica_ia_detalhe` |
| Compatibilidade | `/politica-ia/etapa/<etapa>/` (GET/POST) redireciona para o canvas |
| Template | `interface_no_code/templates/interface_no_code/politica_ia/canvas.html` |
| Views | `interface_no_code/views_ia.py` — `PoliticaIADetalheView` (GET lê / POST salva), `PoliticaIAFluxoView` (redirect) |
| Serviço | `interface_no_code/services/politica_ia.py` — `criar_rascunho`, `publicar`, `gerar_minuta`, validações |

### 1.2 As 10 seções (ordem de leitura)

| # | slug | Título |
|---|------|--------|
| 1 | `conformidade` | Conformidade e propósito |
| 2 | `provedores` | Provedores de LLM |
| 3 | `tools` | Ferramentas e capacidades |
| 4 | `isolamento` | Isolamento e execução |
| 5 | `a2a` | Conexões entre agentes (A2A) |
| 6 | `plugins` | Plugins |
| 7 | `skills` | Skills |
| 8 | `autonomia` | Autonomia e aprovação |
| 9 | `lgpd` | Dados e privacidade (LGPD) |
| 10 | `publicacao` | Revisão e publicação |

### 1.3 Decisões de UX

- **Padrão visível por padrão:** a política ativa aparece aberta no canvas; o rascunho
  novo nasce com valores default seguros.
- **Uma `<form>` com 10 `<section id="secao-*">`:** um único envio, sem estado parcial
  entre etapas (sem "perguntar de novo" ao voltar).
- **Nav lateral sticky** com scrollspy + **barra sticky** Salvar/Publicar.
- **GET não cria rascunho** — só o POST cria/edita (evita lixo no banco por visita).
- **Erros por seção:** validação agrupa o erro por slug e redireciona para
  `#secao-<slug>` (o campo hidden `ancora` preserva a seção no POST).
- **Pré-visualização** do documento (`gerar_minuta`) ao lado do formulário.
- **Linguagem leiga:** rótulos em português simples (ex.: permissão
  `sandbox:execute` → "Executar código em ambiente isolado"); ferramentas nativas
  (checkbox/radio/inputs HTML) em vez de widgets exóticos; opções avançadas
  (A2A/plugins/skills) ficam nas seções 5–7, depois do básico.

### 1.4 Gate de publicação (política é a página inicial)

Enquanto o tenant **não publicou** a política, o
`interface_no_code.middleware.PoliticaIAGateMiddleware` redireciona
qualquer rota autenticada para o canvas `/politica-ia/` — a política vira
a página inicial e o resto da plataforma só é liberado depois de concluída.

| Regra | Detalhe |
|-------|---------|
| Gatilho | `PoliticaIA` sem versão `ativo=True` para o `request.tenant` |
| Liberação | Publicação (`acao=publicar`) → redirect para a home |
| Fora do gate | Super admin sem tenant (`request.tenant is None`), anônimos, `login`/`logout`, `health`, setup inicial e `/static/`, `/media/`, `/admin/` |
| Sem loop | O próprio canvas é sempre liberado (`politica_ia_detalhe`/`politica_ia_etapa`) |
| Ordem | Registrado **após** `TenantGatekeeperMiddleware` (depende do `request.tenant`) |

Testes: `interface_no_code/tests/test_gate_politica_ia.py` (8).

### 1.5 Validação (serviço)

```python
PROVEDORES_VALIDOS  # BYOK ∪ plataforma (slugs conhecidos)
CATEGORIAS_TOOLS_VALIDAS  # leitura, escrita, exclusao, rede_externa, sistema
PERMISSOES_PLUGIN_VALIDAS  # sandbox:execute, network:egress, fs:write
```

`validar_provedores` / `validar_categorias_tools` / `validar_permissoes_plugin`
rejeitam valores fora da lista (fail-closed na entrada). Publicação exige
`publicar(politica)` (limpa o rascunho e ativa a versão).

---

## 2. Enforcement fail-closed em tempo de execução

### 2.1 Princípio

> **Se não houver política ativa para o tenant, tudo é bloqueado.**

A política é carregada uma vez por sessão e injetada no `state_data` do grafo:

- `agente_runtime/grafo/politica_guardrails.py` → `carregar_politica_tenant(tenant_id)`
  retorna `{}` (fail-closed) se não há `PoliticaIA` ativa.
- `agente_runtime/grafo/runtime_react.py` injeta `estado["politica_ia"]` antes do
  `grafo.invoke`.
- `EstadoReact` (`agente_runtime/grafo/react_loop_helpers.py`) **declara** o campo
  `politica_ia: dict` no schema do LangGraph — sem declarar, o LangGraph descarta a
  chave e os nodes nunca enxergam a política (bug corrigido nesta rodada, ver §3.1).

### 2.2 Guardrails (`politica_guardrails.py`)

Toda função devolve `(ok, motivo)`; `ok == False` ⇒ o nó chamador **bloqueia**.

| Função | Regras principais (fail-closed) |
|--------|--------------------------------|
| `verificar_provedor_llm` | Lista `provedores_permitidos` vazia ⇒ bloqueado; provedor fora da lista ⇒ bloqueado |
| `verificar_tool` | Categorias vazias ⇒ bloqueado; categoria da tool fora das permitidas ⇒ bloqueado; lista nominal `tools_proibidas` prevalece |
| `verificar_a2a` | `a2a_habilitado` falso ⇒ bloqueado; `auth_type='none'` com autenticação obrigatória ⇒ bloqueado; **sem domínios na whitelist ⇒ bloqueado**; compara só o host (porta não é critério) |
| `verificar_plugin` | `plugin_habilitado` falso ⇒ bloqueado; classificação acima do máximo ⇒ bloqueado; checksum obrigatório ausente ⇒ bloqueado; permissão fora da whitelist ⇒ bloqueado |
| `verificar_skill` | `skill_habilitada` false ⇒ bloqueado; scan real de padrões perigosos (`os.system`, `subprocess`, `eval(`, `exec(`, `__import__`) via `_contem_padrao_perigoso`; dependência fora da lista aprovada ⇒ bloqueado (**nome base** — `pandas>=2.0` casa com `pandas`; lista vazia não aprova nada) |
| `verificar_dados_sensiveis` / `verificar_rede_externa` | Flags da política (anonimização obrigatória, rede externa) |

### 2.3 Onde a política é aplicada

| Ponto | Arquivo | Protege |
|-------|---------|---------|
| Provedor LLM antes de construir o modelo | `agente_runtime/grafo/nodes/agente_node.py` | Só chama LLM com provedor autorizado |
| Tool antes do broker | `agente_runtime/grafo/nodes/ferramenta_node.py` | Bloqueia tool com `Execução bloqueada: <motivo>` e audita |
| Delegação A2A | `a2a_hub/services/bridge.py` (`bridge.delegar_tarefa`) | Nenhuma delegação sai do tenant sem política + whitelist |
| Instalação/ativação de plugin | `plugin/views.py` → `_bloqueio_politica_plugin` (6 pontos) | Ativação, importação e execução de componentes |
| Criação/importação de skill | `skills/views.py` → `_bloqueio_politica_skill` (5 pontos) | Upload, import de zip e criação via wizard |

Os wrappers `_bloqueio_politica_plugin` / `_bloqueio_politica_skill` fazem import local
da função do grafo (evita ciclo `views ↔ grafo`) e **retornam `None` (permitido) só
para contexto de plataforma** (superuser sem departamento) — para tenant, é
fail-closed.

---

## 3. Correções de bugs aplicadas nesta rodada

| # | Bug | Impacto | Correção |
|---|-----|---------|----------|
| 3.1 | `EstadoReact` não declarava `politica_ia` | **O LangGraph descartava a chave** ao entrar no grafo: todos os guardrails liam `{}` e bloqueiam (ou, pior, o enforcement "existia" mas nunca via a política real) | Campo declarado no TypedDict do schema |
| 3.2 | `RoteadorLLM._extract_vault_ref` inexistente | `AttributeError` em `modelos.py`/fallback (2 testes + erro real em runtime) | `@staticmethod` delegando para `extrair_vault_ref` (fonte única da regra) |
| 3.3 | `resolver_provedores` descartava `platform_api_key_vault_ref` no fallback | Fallback para o provedor padrão perdia a chave da plataforma (regra do item 4: BYOK de um provedor nunca reaproveita o de outro) | Passos 3/4 carregam a config da plataforma quando existir |
| 3.4 | `McpCredentialService.salvar_credencial` com `vault=None` | `AttributeError: 'NoneType' object has no attribute 'set_secret'` | Fail-closed com `VaultIndisponivel` (sem Vault não há onde gravar segredo) |
| 3.5 | `VAULT_MODE=""` tratado como "desconhecido" | Estado válido (sem Vault, lê `.env`) derrubava o boot | Caso separado: `""` → `None`; só modos realmente desconhecidos falham alto |
| 3.6 | Teste de anonimização com regex errada (`\*\*\.` = 2 asteriscos) | Falso-positivo de 3 falhas | `\*{3}\.\*{3}\.\*{3}-` (literal `***.***.***-`) |
| 3.7 | `SetupPrimeiroAcessoMiddleware` redirecionava ~168 testes | Sem superuser no DB de teste, tudo ia para `/super-admin/primeiro-acesso/` | Seed de superuser no `django_db_setup` **+ reaplicação por teste** (`@django_db(transaction=True)` faz flush e apagava o seed) |
| 3.8 | Template escondia o aviso "ainda não está conectada" quando havia modelo padrão | Usuário sem chave via o chat "funcionando" sem aviso | `if ia_nao_conectada` (o `modelo_padrao` vira aviso informativo próprio) |
| 3.9 | Teste de plugin com campos antigos (`nome`/`versao`/`ativo`) | `TypeError` no model atual | Atualizado para `name`/`version`/`is_enabled`/`component_type` |
| 3.10 | TTL de aprovação (72h) envelhecido de 3h no teste | Sweep não expirava a aprovação | Teste envelhece para 75h |
| 3.11 | `SANDBOX_VM_*` ausente do `.env.example` | Setup incompleto | 5 variáveis documentadas |
| 3.12 | Estados manuais de teste sem `politica_ia` | Fail-closed bloqueava antes do que o teste queria exercitar | Fixture factory `politica_liberada` no `conftest.py` raiz + `politica_ia` nos estados de teste |

---

## 4. Testes

| Arquivo | Nº | Cobre |
|---------|----|-------|
| `interface_no_code/tests/test_canvas_politica_ia.py` | 8 | Render do canvas, GET sem rascunho, POST por seção, validação, publicação, redirecionamento do fluxo antigo |
| `interface_no_code/tests/test_gate_politica_ia.py` | 8 | Gate: redireciona sem política, canvas sempre liberado, publicação libera e cai na home, anônimo/superuser/fora do gate |
| `a2a_hub/tests/test_politica_a2a.py` | 7 | Delegação bloqueada sem política/domínios/auth |
| `plugin/tests/test_politica_plugin.py` | 11 | Ativação/importação bloqueadas por classificação/checksum/permissão |
| `skills/tests/test_politica_skill.py` | 12 | Criação/importação bloqueadas por scan, dependências e flag `skill_habilitada` |
| `agente_runtime/tests/test_politica_guardrails.py` | 31 | Unidade de todos os guardrails (incl. normalização de dependência, listas vazias) |

Fixtures: `politica_liberada` (conftest raiz) cria política ativa liberando provedor
`openai` + categorias `leitura,escrita` para os testes de integração do grafo.

---

## 5. Gates

```bash
ruff check .                       # ✓ All checks passed
ruff format --check .              # ✓ 657 arquivos formatados
python manage.py check             # ✓ 0 issues
python manage.py makemigrations --check --dry-run   # ✓ No changes detected
python scripts/lint_ratchet.py     # ✓ 657 = baseline (dívida não sobe)
python scripts/validate_traceability.py --sync --inject
python -m pytest -q                # suíte completa
```

---

## 6. Referências

- [`governanca/politica-ia.md`](governanca/politica-ia.md) — política normativa (system prompt)
- [`governanca/README.md`](governanca/README.md) — índice do SGIA
- [`../AGENTS.md`](../AGENTS.md) — garantias de produção e padrões
- `docs/standards/python.md` — padrões de código (coesão, acoplamento, testes)

---

## 7. MCP: presença ≠ autorização (rodada 14/12/2026)

Os presets MCP `system_base` chegam a **todos** os tenants (biblioteca da
empresa). Isso **não** os ativa. Um servidor MCP só fica ativo quando:

1. está **vinculado ao agente** (`AgentTemplate.mcp_servers`); e
2. está **liberado pela Política de IA** ativa do tenant (seção MCP: interruptor,
   presets permitidos/proibidos e categorias permitidas).

Antes desta rodada, `verificar_mcp()` existia mas **não era chamado** — e as
tools MCP, sem `metadata.tool_category`, caíam em `verificar_tool` e eram
negadas por "sem categoria declarada". Resultado duplo: MCP autorizado não
executava e a lista de presets/categorias da política não valia nada.

| Garantia | Onde |
|---|---|
| Dispatch por origem: `mcp_*` → seção MCP; demais → `verificar_tool` | `agente_runtime/grafo/politica_guardrails.py::verificar_autorizacao_tool` |
| Montagem só com MCP liberado + metadados de origem na tool | `ferramentas/bridge_mcp.py::tools_mcp_para_agente` |
| Execução relê a política (vínculo antigo não sobrevive à mudança) | `ferramentas/bridge_mcp.py::executar` |
| Política ativa no contexto da sessão | `agente_runtime/grafo/runtime_react.py::_contexto` |
| Sem política ativa ⇒ nada montado nem executado (fail-closed) | testes de `ferramentas/tests/test_bridge_mcp_politica.py` |

Regra: **presença na biblioteca ou vínculo com o agente não é autorização.**
Violação de preset/categoria é bloqueada com motivo explícito; conector sem
preset de origem é inidentificável e, sob allowlist positiva, falha fechado.

Dívida registrada: `mcp_hub/services/bridge.py` tem um segundo
`tools_mcp_para_agente` **sem** a política e sem chamadores. Removê-lo exige
`mcp_hub/**` em `allowedPaths` (ver feature 038).
