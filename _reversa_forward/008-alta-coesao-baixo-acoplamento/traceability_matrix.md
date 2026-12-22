# Matriz de Rastreabilidade — Feature 008: Alta Coesão / Baixo Acoplamento

> Identificador: `008-alta-coesao-baixo-acoplamento`
> Data: `2026-09-21`
> Total de arquivos mapeados: **738** (exceto tooling do Reversa, node_modules e migrations — mesma fronteira do ruff)

---

## Formato

| Coluna | Descrição |
|--------|-----------|
| **Arquivo** | Caminho relativo do arquivo `.py` |
| **Responsabilidade** | Descrição curta (usada no `# TRACE:`) |
| **Dependências** | Arquivos/módulos que este importa (seta →) |
| **Dependentes** | Arquivos que importam este (seta ←) |
| **Hot Path** | `SIM` se está no caminho crítico de latência |
| **Refatoração** | Fase/Ação no `actions.md` que toca este arquivo |

---

## Core do Grafo (`agente_runtime/grafo/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `agente_runtime/grafo/react_loop.py` | Orquestração ReAct: nodes, live_status, system_prompt, auditoria | `checkpointer`, `modelo`, `roteador`, `ferramentas.toolbus`, `auditoria.registro`, `multi_tenant` | `tasks.py`, `views.py`, `streaming.py` | **SIM** | FASE 2: Fachada compatível (T029) |
| `agente_runtime/grafo/runtime_react.py` | RuntimeReact refatorado: cache + batch + nodes | `nodes.*`, `graph_cache`, `live_status`, `system_prompt`, `auditoria` | `react_loop.py` (fachada), `tasks.py` | **SIM** | FASE 2: T028 |
| `agente_runtime/grafo/nodes/base.py` | `BaseNode` — `__slots__`, `weakref`, `__call__` abstrato | — | `agente_node.py`, `gate_node.py`, `ferramenta_node.py`, `decidir_node.py`, `apos_gate_node.py` | Não | FASE 2: T020 |
| `agente_runtime/grafo/nodes/agente_node.py` | `AgenteNode` — LLM + retry + live_status steps | `base.py`, `modelo`, `roteador`, `pricing` | `runtime_react.py` | **SIM** | FASE 2: T021 |
| `agente_runtime/grafo/nodes/gate_node.py` | `GateNode` — aprovação humana via `interrupt()` | `base.py`, `multi_tenant.services`, `ferramentas.toolbus` | `runtime_react.py` | **SIM** | FASE 2: T022 |
| `agente_runtime/grafo/nodes/ferramenta_node.py` | `FerramentaNode` — execução tools + audit | `base.py`, `ferramentas.toolbus`, `auditoria.registro` | `runtime_react.py` | **SIM** | FASE 2: T023 |
| `agente_runtime/grafo/nodes/decidir_node.py` | `DecidirNode` — roteamento puro stateless | `base.py` | `runtime_react.py` | Não | FASE 2: T024 |
| `agente_runtime/grafo/nodes/apos_gate_node.py` | `AposGateNode` — pós-aprovação | `base.py` | `runtime_react.py` | Não | FASE 2: T025 |
| `agente_runtime/grafo/graph_cache.py` | `GraphCache` — fingerprint → CompiledGraph | `langgraph` | `runtime_react.py` | **SIM** | FASE 2: T026 |
| `agente_runtime/grafo/live_status.py` | `BatchLiveStatus` — acumula steps, flush 1x/turno | `agente_runtime.models` | `runtime_react.py` | **SIM** | FASE 2: T027 |
| `agente_runtime/grafo/checkpointer.py` | Checkpointer Django para LangGraph | `AgentSession` | `react_loop.py`, `runtime.py` | Não | Estável |
| `agente_runtime/grafo/modelo.py` | Factory de chat models (BYOK) | `billing_byok.roteador` | `react_loop.py`, `runtime_react.py` | **SIM** | Estável |
| `agente_runtime/grafo/registry.py` | Registry de blueprints | `especificacao.spec` | `tasks.py` | Não | Estável |
| `agente_runtime/grafo/loop.py` | Grafo linear legado (polling-based) | `registro.py`, `verificacao` | `runtime.py` | Não | Depreciado |
| `agente_runtime/grafo/runtime.py` | Runtime legado | `loop.py`, `checkpointer` | `tasks.py` (legacy) | Não | Depreciado |

---

## Ferramentas (`ferramentas/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `ferramentas/toolbus.py` | Core ToolBus: registry global, execução com allowlist, auditoria | `tools_builtin`, `tools_nativos`, `tools_deterministicas` | `ferramentas.py`, `rest_bridge.py`, `react_loop.py` | **SIM** | Estável (auto-import preservado) |
| `ferramentas/tools_builtin.py` | 7 tools built-in (file, web, sql, viz, supervisão) | `toolbus.registrar_tool` | `toolbus.py` (auto-import) | **SIM** | FASE 1: Mover para `builtins/` |
| `ferramentas/tools_deterministicas.py` | 6 tools determinísticas | `toolbus.registrar_tool` | `toolbus.py` (auto-import) | Baixo | FASE 1: Manter 2, mover 4 (T016-T017) |
| `ferramentas/nativos/tier1/validar_cpf_cnpj.py` | Tool: validação CPF/CNPJ algoritmo | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/formatar_cpf_cnpj.py` | Tool: formatação CPF/CNPJ | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/formatar_moeda_br.py` | Tool: formatação moeda BR | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/converter_data_br.py` | Tool: conversão data BR/ISO | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/validar_chave_nfe.py` | Tool: validação chave NF-e | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/buscar_cep.py` | Tool: consulta CEP ViaCEP | `toolbus.registrar_tool`, `httpx` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/ler_pdf.py` | Tool: extração texto PDF | `toolbus.registrar_tool`, `pymupdf` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/ler_excel.py` | Tool: leitura Excel/CSV | `toolbus.registrar_tool`, `pandas` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/gerar_excel.py` | Tool: geração Excel | `toolbus.registrar_tool`, `pandas` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier1/converter_csv_excel.py` | Tool: conversão CSV↔Excel | `toolbus.registrar_tool`, `pandas` | `nativos/__init__.py` | **SIM** | FASE 1: T011 |
| `ferramentas/nativos/tier2/ler_pdf_tabelas.py` | Tool: extração tabelas PDF | `toolbus.registrar_tool`, `pymupdf` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier2/gerar_pdf.py` | Tool: geração PDF texto | `toolbus.registrar_tool`, `pymupdf` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier2/criar_grafico.py` | Tool: gráficos matplotlib | `toolbus.registrar_tool`, `matplotlib` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier2/calcular_dias_uteis.py` | Tool: dias úteis BR | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier2/ler_xml_nf_e.py` | Tool: parsing XML NF-e | `toolbus.registrar_tool`, `xml.etree` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier2/hash_texto.py` | Tool: hash MD5/SHA1/SHA256 | `toolbus.registrar_tool`, `hashlib` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier2/contar_tokens.py` | Tool: estimativa tokens tiktoken | `toolbus.registrar_tool`, `tiktoken` | `nativos/__init__.py` | **SIM** | FASE 1: T012 |
| `ferramentas/nativos/tier3/ler_docx.py` | Tool: leitura DOCX | `toolbus.registrar_tool`, `python-docx` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/gerar_docx.py` | Tool: geração DOCX | `toolbus.registrar_tool`, `python-docx` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/criar_pptx.py` | Tool: geração PPTX | `toolbus.registrar_tool`, `python-pptx` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/comprimir_pdf.py` | Tool: compressão PDF | `toolbus.registrar_tool`, `pymupdf` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/juntar_pdfs.py` | Tool: merge PDFs | `toolbus.registrar_tool`, `pymupdf` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/dividir_pdf.py` | Tool: split PDF | `toolbus.registrar_tool`, `pymupdf` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/resumo_texto.py` | Tool: resumo extrativo | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/validar_email.py` | Tool: validação email + MX | `toolbus.registrar_tool`, `dns.resolver` | `nativos/__init__.py` | **SIM** | FASE 1: T013 |
| `ferramentas/nativos/tier3/formatar_texto.py` | Tool: formatação strings (movida de deterministicas) | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T013, T016 |
| `ferramentas/nativos/tier3/contar_palavras.py` | Tool: contagem palavras/chars (movida de deterministicas) | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T013, T016 |
| `ferramentas/nativos/tier3/extrair_regex.py` | Tool: extração regex (movida de deterministicas) | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T013, T016 |
| `ferramentas/nativos/tier3/truncar_texto.py` | Tool: truncamento inteligente (movida de deterministicas) | `toolbus.registrar_tool` | `nativos/__init__.py` | **SIM** | FASE 1: T013, T016 |
| `ferramentas/mcp.py` | Cliente MCP (STDIO/SSE/Streamable HTTP) | `mcp_hub.models` | `ferramentas.py`, `react_loop.py` | **SIM** | Estável |
| `ferramentas/rest_bridge.py` | REST tools dinâmicas | `RestToolConfig` | `ferramentas.py`, `react_loop.py` | Médio | Estável |
| `ferramentas/bridge_mcp.py` | Bridge MCP → LangChain tools | `mcp`, `langchain` | `ferramentas.py` | **SIM** | Estável |
| `ferramentas/registro.py` | Registry legado (3 tools) | — | `ferramentas.py` (legacy) | Não | Depreciado |
| `agente_runtime/ferramentas.py` | `montar_tools()` — junta ToolBus + REST + MCP + Plugins | `toolbus`, `rest_bridge`, `bridge_mcp`, `plugin` | `react_loop.py`, `tasks.py` | **SIM** | Estável |

---

## Interface No-Code (`interface_no_code/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `interface_no_code/views/auth.py` | `registro` (onboarding) | `forms.OnboardingForm`, `auth.login` | `views.py` (fachada) | Não | FASE 4: T051 |
| `interface_no_code/views/chat.py` | `chat_agente`, `nova_sessao`, `retry_sessao`, `encerrar_sessao`, `chat_status_ajax` | `agente_runtime.tasks`, `AgentSession`, `TenantModelConfig` | `views.py` (fachada) | **SIM** | FASE 4: T052 |
| `interface_no_code/views/dashboard.py` | `home`, `painel_executivo` | `CustoRecurso`, `SessionStep`, `ApprovalRequest` | `views.py` (fachada) | **SIM** | FASE 4: T053 |
| `interface_no_code/views/inbox.py` | `inbox_aprovacao`, `decidir_aprovacao` | `ExecutionRequest`, `ExecutionBroker`, `InboxDeAprovacao` | `views.py` (fachada) | **SIM** | FASE 4: T054 |
| `interface_no_code/views/sessao.py` | `relatorio_sessao` | `AgentSession`, `SessionStep`, `TraceEvent` | `views.py` (fachada) | Médio | FASE 4: T055 |
| `interface_no_code/views/admin.py` | `super_admin_portal` | `Tenant`, `Department`, `Employee` | `views.py` (fachada) | Baixo | FASE 4: T056 |
| `interface_no_code/views/orquestracao.py` | `painel_orquestracao` | `AgentWorkflow`, `WorkflowAgent`, `AgentSession` | `views.py` (fachada) | Baixo | FASE 4: T057 |
| `interface_no_code/views/conhecimento.py` | `listar_conhecimento`, `upload_conhecimento`, `melhorar_texto` | `RagDocumento`, `RoteadorLLM` | `views.py` (fachada) | Médio | FASE 4: T058 |
| `interface_no_code/views/utils.py` | Helpers compartilhados | — | `views/*.py` | Não | FASE 4: T059 |
| `interface_no_code/views_painel.py` | Custos e segurança dashboard | `observabilidade.metrics`, `CustoRecurso` | `urls.py` | Médio | Estável |
| `interface_no_code/views_tools.py` | CRUD Tools REST | `RestToolConfig` | `urls.py` | Baixo | Estável |
| `interface_no_code/views_governanca.py` | Governance levels UI | `GovernanceLevel`, `Employee` | `urls.py` | Baixo | Estável |
| `interface_no_code/views_equipe.py` | Wizard agente/equipe | `AgentTemplate`, `skills`, `equipe_kit` | `urls.py` | Médio | Estável |
| `interface_no_code/views_config.py` | Configurações consolidadas | Multi-app | `urls.py` | Baixo | Estável |
| `interface_no_code/streaming.py` | SSE streaming chat | `react_loop.RuntimeReact` | `views.py` | **SIM** | Estável |
| `interface_no_code/services/equipe_kit.py` | `aplicar_kit_harness()` — injeta tools + flags | `AgentTemplate`, `KIT_TOOLS`, `KIT_SPEC_FLAGS` | `views_equipe.py`, `views.py` | **SIM** | Preservado |

---

## Multi-Tenant (`multi_tenant/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `multi_tenant/models.py` | Tenant, Department, Employee, GovernanceLevel | Django auth | **QUASE TODOS** | **SIM** | Estável |
| `multi_tenant/services.py` | ExecutionBroker, PolicyRule, ResourceScope | `models.py` | `react_loop.py` (gate), `inbox.py` | **SIM** | Estável |

---

## Billing BYOK (`billing_byok/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `billing_byok/services/roteador.py` | Roteamento LLM, 13 providers, cache | `models.py`, `vault.py` | `react_loop.py`, `modelo.py`, `views.py` | **SIM** | Estável |
| `billing_byok/services/pricing.py` | Cálculo custo por ModelPricing | `models.py` | `react_loop.py` (_custo, _registrar_uso) | **SIM** | Estável |
| `billing_byok/services/gatekeeper.py` | Verifica tenant ativo | `models.py` | `tasks.py` (Gatekeeper) | Baixo | Simplificado |
| `billing_byok/services/cache.py` | Cache LLM via Redis/django-redis | `django_redis` | `roteador.py` | **SIM** | Estável |
| `billing_byok/services/vault.py` | Integração Vault (mock/HashiCorp) | — | `roteador.py` | Baixo | Estável |

---

## Auditoria (`auditoria/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `agente_runtime/auditoria/registro.py` | `registrar_uso_llm`, `registrar_evento`, `registrar_custo` | `models.py` | `react_loop.py` | **SIM** | Estável |
| `auditoria/views.py` | Dashboard auditoria, timeline, grafo, score | `models.py`, `SessionIO` | `urls.py` | Médio | Estável |

---

## Observabilidade (`observabilidade/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `observabilidade/compliance.py` | LGPD + PL 2338: anonimização, exportação, retenção, DPIA | `AgentTraceEvent`, `CustoRecurso` | `management/commands/compliance_run.py` | Baixo | Estável |
| `observabilidade/metrics.py` | Métricas agente/modelo, custo por período | `CustoRecurso` | `views_painel.py` | Médio | Estável |
| `observabilidade/evals.py` | Avaliação automática agentes | — | — | Baixo | Estável |

---

## MCP Hub (`mcp_hub/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `mcp_hub/models.py` | McpPreset, McpServerConnector | — | `presets/`, `management/commands/` | Baixo | Estável |
| `mcp_hub/management/commands/seed_mcp_presets.py` | Seed 60+ presets | `models.py` | Deploy | Baixo | FASE 3: T044 |
| `mcp_hub/presets/base.py` | Helpers OAuth/API key | — | `presets/*.py` | Não | FASE 3: T041 |
| `mcp_hub/presets/google_workspace.py` | 8 presets Google | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/microsoft_365.py` | 5 presets M365 | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/azure.py` | 2 presets Azure | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/microsoft_tools.py` | 4 presets MS Tools | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/docs_planilhas.py` | 4 presets Docs | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/messaging.py` | 4 presets Messaging | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/gestao.py` | 10 presets Gestão | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/code.py` | 2 presets Code | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/financeiro.py` | 5 presets Financeiro | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/crm.py` | 5 presets CRM | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/busca.py` | 3 presets Busca | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/dados.py` | 2 presets Dados | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/infra.py` | 4 presets Infra | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/monitor.py` | 3 presets Monitor | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/verticais_brasil.py` | 3 presets BR (Fiscal, Agro, Jurídico) | `base.py` | `__init__.py` | Não | FASE 3: T042 |
| `mcp_hub/presets/__init__.py` | `PRESETS = merge` de todos | `*.py` | `seed_mcp_presets.py` | Não | FASE 3: T043 |

---

## Skills (`skills/`)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `skills/business.py` | Compilação + persistência skills (hierarquia empresa→depto→agente) | `especificacao.spec`, `models.py` | `views_equipe.py`, `react_loop.py` | Médio | Estável |
| `skills/models.py` | Skill, SkillVersion, AgentSkill, Catalog | — | `business.py` | Baixo | Estável |
| `skills/creator.py` | Wizard criação skill | — | `views_equipe.py` | Baixo | Estável |
| `skills/analyzer.py` | Análise skill → spec | — | `creator.py` | Baixo | Estável |

---

## Scripts de Validação (Novos)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `scripts/validate_traceability.py` | Valida `# TRACE:` em todos .py | `traceability_matrix.md` | CI/CD | Não | FASE 0: T002 |

---

## Legenda

- **Hot Path = SIM**: Arquivo no caminho crítico de latência (LLM call, tool exec, live_status write, allowlist check)
- **Refatoração**: Fase/Ação no `actions.md` — "Estável" = não será alterado, "Depreciado" = legado mantido para compat
- **Dependências/Dependentes**: Setas lógicas de importação (→ importa, ← importado por)
---

## Tools Novas (Fase 1 - Refatoração)

### Tier 1 - Alto valor, baixa complexidade (10 tools)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|

### Tier 2 - Alto valor, média complexidade (8 tools)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|

### Tier 3 - Valor médio, complexidade variada (12 tools)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|

### Builtins - 7 tools HARNESS_TOOLS (SEMPRE ativas)

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `ferramentas/builtins/file_skill_office.py` | Tool built-in: file_skill_office - sandbox files | `toolbus.registrar_tool`, `django.conf.settings` | `builtins/__init__.py` | **SIM** | FASE 1: T019 |
| `ferramentas/builtins/web_skill.py` | Tool built-in: web_skill - HTTP com allowlist | `toolbus.registrar_tool`, `permissoes.filtro_saida`, `httpx` | `builtins/__init__.py` | **SIM** | FASE 1: T019 |
| `ferramentas/builtins/comm_skill.py` | Tool built-in: comm_skill - comunicados mutáveis | `toolbus.registrar_tool` | `builtins/__init__.py` | **SIM** | FASE 1: T019 |
| `ferramentas/builtins/analise_sql.py` | Tool built-in: analise_sql - DuckDB read-only | `toolbus.registrar_tool`, `ferramentas.duckdb_engine` | `builtins/__init__.py` | **SIM** | FASE 1: T019 |
| `ferramentas/builtins/gerar_visualizacao.py` | Tool built-in: gerar_visualizacao - gráficos SVG/HTML | `toolbus.registrar_tool`, `ferramentas.visualizacao` | `builtins/__init__.py` | **SIM** | FASE 1: T019 |
| `ferramentas/builtins/supervisao_departamento.py` | Tool built-in: supervisao_departamento - métricas operacionais | `toolbus.registrar_tool`, `ferramentas.supervisao` | `builtins/__init__.py` | **SIM** | FASE 1: T019 |

### __init__.py dos Tiers e Builtins

| Arquivo | Responsabilidade | Dependências | Dependentes | Hot Path | Refatoração |
|---------|------------------|--------------|-------------|----------|-------------|
| `ferramentas/nativos/tier1/__init__.py` | Tools nativas Tier 1: alto valor, baixa complexidade (10 tools) | 10 tools | `nativos/__init__.py` | Não | FASE 1: T014 |
| `ferramentas/nativos/tier2/__init__.py` | Tools nativas Tier 2: alto valor, média complexidade (8 tools) | 8 tools | `nativos/__init__.py` | Não | FASE 1: T014 |
| `ferramentas/nativos/tier3/__init__.py` | Tools nativas Tier 3: valor médio, complexidade variada (12 tools) | 12 tools | `nativos/__init__.py` | Não | FASE 1: T014 |
| `ferramentas/nativos/__init__.py` | Tools nativas: agrega Tier 1, 2 e 3 (30 tools) | `tier1`, `tier2`, `tier3` | `toolbus.py` (auto-import) | Não | FASE 1: T015 |
| `ferramentas/builtins/__init__.py` | Tools built-in: 7 tools infraestrutura (HARNESS_TOOLS) | 7 tools | `toolbus.py` (auto-import) | Não | FASE 1: T019 |


## Cobertura Completa (sync automático)

| `a2a_hub/__init__.py` | App A2A Hub — marketplace e runtime de conexoes agent↔agent via protocolo A2A. | — | — | Não | — |
| `a2a_hub/admin.py` | Admin do A2A Hub. | — | — | Não | — |
| `a2a_hub/apps.py` | Config do app A2A Hub. | — | — | Não | — |
| `a2a_hub/forms.py` | Forms do A2A Hub. | — | — | Não | — |
| `a2a_hub/models.py` | Models do A2A Hub — Agent Cards, Connectors e Delegation Log. | — | — | Não | — |
| `a2a_hub/services/__init__.py` | Services do A2A Hub. | — | — | Não | — |
| `a2a_hub/services/bridge.py` | Bridge A2A — delegacao de tarefas entre agentes via a2a-sdk. | — | — | Não | — |
| `a2a_hub/tests/__init__.py` | Pacote a2a_hub/tests — importações e exports | — | — | Não | — |
| `a2a_hub/tests/test_auth_credenciais.py` | Testes da credencial A2A via Vault (T137). | — | — | Não | — |
| `a2a_hub/tests/test_bridge.py` | Testes do bridge A2A. | — | — | Não | — |
| `a2a_hub/tests/test_contrato_delegacao.py` | Testes do contrato de resposta da delegação A2A (T150). | — | — | Não | — |
| `a2a_hub/tests/test_egress.py` | Testes da T134 no bridge A2A: endpoints de metadata são bloqueados. | — | — | Não | — |
| `a2a_hub/tests/test_isolamento.py` | Item 31: empresa A não lê nem altera Agent Card A2A da empresa B. | — | — | Não | — |
| `a2a_hub/tests/test_models.py` | Testes dos models do A2A Hub. | — | — | Não | — |
| `a2a_hub/tests/test_views.py` | Testes das views do A2A Hub. | — | — | Não | — |
| `a2a_hub/urls.py` | URLs do app A2A Hub. | — | — | Não | — |
| `a2a_hub/views.py` | Views do A2A Hub — marketplace e runtime de conexoes agent↔agent. | — | — | Não | — |
| `agent_designer/__init__.py` | Pacote agent_designer — importações e exports | — | — | Não | — |
| `agent_designer/apps.py` | Configuração do app agent_designer (Django AppConfig) | — | — | Não | — |
| `agent_designer/tests/__init__.py` | Pacote agent_designer/tests — importações e exports | — | — | Não | — |
| `agent_designer/tests/test_isolamento.py` | Item 31: empresa A não lê nem edita agente da empresa B. | — | — | Não | — |
| `agent_designer/urls.py` | URLs do agent_designer — criação, edição e gerenciamento de agentes. | — | — | Não | — |
| `agent_designer/views.py` | Views do agent_designer — criação, edição e gerenciamento de agentes. | — | — | Não | — |
| `agent_designer/views_agendamento.py` | Views de agendamento (tarefas rotineiras) do agent_designer. | — | — | Não | — |
| `agent_designer/views_auditoria.py` | View de auditoria por agente do agent_designer. | — | — | Não | — |
| `agent_designer/views_chat_teste.py` | Endpoint de teste sincrono para agente no designer. | — | — | Não | — |
| `agente_runtime/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `agente_runtime/admin.py` | Admin do app agente_runtime. | — | — | Não | — |
| `agente_runtime/agendamento.py` | Tarefas rotineiras do agente (gatilhos e temporizador). | — | — | Não | — |
| `agente_runtime/apps.py` | Configuração do app agente_runtime. | — | — | Não | — |
| `agente_runtime/auditoria/__init__.py` | Event store e medição de custo da execução de agentes. | — | — | Não | — |
| `agente_runtime/especificacao/__init__.py` | Especificação declarativa do agente (AgentSpec) e parser de SKILL.md. | — | — | Não | — |
| `agente_runtime/especificacao/skill_parser.py` | Parser de SKILL.md no padrão da Anthropic para AgentSpec. | — | — | Não | — |
| `agente_runtime/especificacao/spec.py` | Especificação declarativa do agente (AgentSpec). | — | — | Não | — |
| `agente_runtime/grafo/__init__.py` | Grafo LangGraph do loop do agente (Perceber-Planejar-Agir-Observar). | — | — | Não | — |
| `agente_runtime/grafo/nodes/__init__.py` | Nodes do grafo ReAct - Class-based com cache e testabilidade. | — | — | Não | — |
| `agente_runtime/grafo/nodes/limite_node.py` | LimiteNode: aviso nao-bloqueante por input e teto absoluto de seguranca (T127). | — | — | Não | — |
| `agente_runtime/grafo/react_loop_helpers.py` | Helpers do react_loop: funções utilitárias extraídas do arquivo monolítico original. | — | — | Não | — |
| `agente_runtime/models.py` | Modelos de runtime do agente do Harness Base PME. | — | — | Não | — |
| `agente_runtime/motor_workflow.py` | Motor de Workflow YAML — parser e executor de workflows declarativos. | — | — | Não | — |
| `agente_runtime/requisitos.py` | RequirementAgent — validação de regras declarativas para agentes. | — | — | Não | — |
| `agente_runtime/runtime_multi_agente.py` | Runtime Multi-Agente — executor sequencial de workflows. | — | — | Não | — |
| `agente_runtime/seguranca/anti_runaway.py` | Anti-Runaway Engine: detecta loops repetitivos na sessão. | — | — | Não | — |
| `agente_runtime/seguranca/observador_custo.py` | Watchdog de orçamento por sessão. | — | — | Não | — |
| `agente_runtime/services/__init__.py` | Serviços do app agente_runtime. | — | — | Não | — |
| `agente_runtime/services/estado_sessao.py` | Transições de estado de ''AgentSession'' com claim atômico (T126). | — | — | Não | — |
| `agente_runtime/tasks.py` | Tasks Celery de execução e retomada de sessões do agente. | — | — | Não | — |
| `agente_runtime/tests/__init__.py` | Pacote agente_runtime/tests — importações e exports | — | — | Não | — |
| `agente_runtime/tests/test_automacao.py` | Testes dos modos de execução (T043) e tarefas rotineiras (T044). | — | — | Não | — |
| `agente_runtime/tests/test_estado_sessao.py` | Testes T126: estados terminais, retry, cancelamento e sweeper de sessões presas. | — | — | Não | — |
| `agente_runtime/tests/test_gate_broker.py` | Testes da T132: decisão do broker obrigatória antes da execução. | — | — | Não | — |
| `agente_runtime/tests/test_historico_chat.py` | Histórico do chat: reducer real e roundtrip de ids (item 12 da auditoria 2.0). | — | — | Não | — |
| `agente_runtime/tests/test_live_status.py` | Testes de T106+T111: live_status no grafo react. | — | — | Não | — |
| `agente_runtime/tests/test_modelo_agente.py` | Testes do modelo configurado no 'AgentTemplate' (T145). | — | — | Não | — |
| `agente_runtime/tests/test_motor_workflow.py` | Testes do Motor de Workflow YAML — agente_runtime/motor_workflow.py | — | — | Não | — |
| `agente_runtime/tests/test_multi_agente.py` | Testes do Runtime Multi-Agente — agente_runtime/runtime_multi_agente.py | — | — | Não | — |
| `agente_runtime/tests/test_rag_optin.py` | Testes do opt-in e da saúde do RAG (T140). | — | — | Não | — |
| `agente_runtime/tests/test_react_loop.py` | Testes do react_loop real: ToolNode, allowlist, gates e auditoria. | — | — | Não | — |
| `agente_runtime/tests/test_regras_configuradas.py` | Testes das regras configuradas aplicadas no grafo real (T148). | — | — | Não | — |
| `agente_runtime/tests/test_requisitos.py` | Testes do RequirementAgent — agente_runtime/grafo/requisitos.py | — | — | Não | — |
| `agente_runtime/tests/test_runtime.py` | Testes do runtime: HITL por interrupt, retomada e medição de custo. | — | — | Não | — |
| `agente_runtime/tests/test_spec.py` | Testes de especificação de agente: AgentSpec e parser de SKILL.md. | — | — | Não | — |
| `agente_runtime/tests/test_system_prompt.py` | Testes de T122: system prompt limpo (sem agendamentos). | — | — | Não | — |
| `agente_runtime/tests/test_trace_custo.py` | Testes do trace e custo reais de cada chamada LLM (T146). | — | — | Não | — |
| `agente_runtime/tests/test_trace_por_mensagem.py` | Serialização de histórico e trace por execução (T165). | — | — | Não | — |
| `agente_runtime/tests/test_verificacao_artefato.py` | Testes da verificação de artefato registrada e visível (T149). | — | — | Não | — |
| `auditoria/__init__.py` | App de auditoria e observabilidade do Harness Base PME. | — | — | Não | — |
| `auditoria/models.py` | Models do app de auditoria. | — | — | Não | — |
| `auditoria/tests/test_auditoria.py` | Testes do app de auditoria. | — | — | Não | — |
| `auditoria/tests/test_conformidade.py` | Testes do score de conformidade LGPD + PL 2338/2023. | — | — | Não | — |
| `auditoria/urls.py` | URLs do app de auditoria. | — | — | Não | — |
| `billing_byok/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `billing_byok/admin.py` | Admin do app billing_byok. | — | — | Não | — |
| `billing_byok/apps.py` | Configuração do app billing_byok. | — | — | Não | — |
| `billing_byok/middleware.py` | Middleware de aplicação para o TenantGatekeeper. | — | — | Não | — |
| `billing_byok/models.py` | Modelos de billing, FinOps e BYOK do Harness Base PME. | — | — | Não | — |
| `billing_byok/services/__init__.py` | Serviços do app billing_byok. | — | — | Não | — |
| `billing_byok/services/modelos.py` | Serviço de modelos: fábrica de chat models LangChain por tenant/agente. | — | — | Não | — |
| `billing_byok/services/orcamento.py` | Orçamento mensal do tenant: gasto real, sincronização e bloqueio (T147). | — | — | Não | — |
| `billing_byok/services/planos.py` | Catálogo padrão de planos de cobrança (T180). | — | — | Não | — |
| `billing_byok/tasks.py` | Tasks Celery de billing/BYOK — espelho de gasto mensal (T147). | — | — | Não | — |
| `billing_byok/tests/test_cache.py` | Testes do cache de LLM — billing_byok/services/cache.py | — | — | Não | — |
| `billing_byok/tests/test_cache_integration.py` | Testes TDD de integração do LLMCache com RoteadorLLM. | — | — | Não | — |
| `billing_byok/tests/test_contrato_provedores.py` | Item 9: teste de contrato opcional com os provedores de verdade. | — | — | Não | — |
| `billing_byok/tests/test_orcamento.py` | Testes do orçamento e gasto mensal do tenant (T147). | — | — | Não | — |
| `billing_byok/tests/test_pricing.py` | Testes TDD do módulo de pricing de tokens LLM. | — | — | Não | — |
| `billing_byok/tests/test_providers.py` | Testes dos provedores LLM expandidos. | — | — | Não | — |
| `billing_byok/tests/test_roteador_fallback.py` | Fallback do roteador não reusa chave BYOK do provedor errado (item 4). | — | — | Não | — |
| `billing_byok/tests/test_vault_hashicorp.py` | Adaptador HashiCorp Vault (KV v2) com transporte fake (T010). | — | — | Não | — |
| `billing_byok/tests/test_vault_modo.py` | Vault: mock recusado fora de desenvolvimento (T176). | — | — | Não | — |
| `billing_byok/tests/test_vault_windows.py` | Item 1: o cofre local não pode gravar '':'' no nome do arquivo (Windows). | — | — | Não | — |
| `conftest.py` | Configuração pytest do projeto. | — | — | Não | — |
| `contexto/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `contexto/admin.py` | Admin do app contexto. | — | — | Não | — |
| `contexto/apps.py` | Configuração do app contexto. | — | — | Não | — |
| `contexto/compactor.py` | Compactor de contexto em escada: truncar → podar → sumarizar. | — | — | Não | — |
| `contexto/models.py` | Modelos do pipeline de contexto. | — | — | Não | — |
| `contexto/pipeline.py` | Pipeline de contexto em cinco camadas por volatilidade. | — | — | Não | — |
| `ferramentas/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `ferramentas/admin.py` | Admin do app ferramentas. | — | — | Não | — |
| `ferramentas/apps.py` | Configuração do app ferramentas. | — | — | Não | — |
| `ferramentas/avaliador_expressao.py` | Avaliador de expressões aritméticas via AST (sem ''eval''). | — | — | Não | — |
| `ferramentas/caminhos.py` | Resolução de caminhos de arquivo escopada por tenant/department (T135). | — | — | Não | — |
| `ferramentas/catalogo.py` | Catálogo único de ferramentas (T130): built-in, REST, MCP e plugins. | — | — | Não | — |
| `ferramentas/duckdb_engine.py` | Engine DuckDB read-only do ToolBus (ferramenta ''analise_sql''). | — | — | Não | — |
| `ferramentas/management/__init__.py` | Pacote ferramentas/management — importações e exports | — | — | Não | — |
| `ferramentas/management/commands/__init__.py` | Pacote ferramentas/management/commands — importações e exports | — | — | Não | — |
| `ferramentas/management/commands/seed_mcp_presets.py` | Seed de presets MCP — delega para o comando canonico do mcp_hub. | — | — | Não | — |
| `ferramentas/models.py` | Modelos do app ferramentas. | — | — | Não | — |
| `ferramentas/sql_seguro.py` | Identificadores SQL seguros para o DuckDB (item 27). | — | — | Não | — |
| `ferramentas/supervisao.py` | Métricas de supervisão de departamento (tool ''supervisao_departamento''). | — | — | Não | — |
| `ferramentas/tests/__init__.py` | Pacote ferramentas/tests — importações e exports | — | — | Não | — |
| `ferramentas/tests/test_allowlist_fontes.py` | Testes da T131: allowlist e gate uniformes para todas as fontes. | — | — | Não | — |
| `ferramentas/tests/test_bloqueio_arquivo_sql.py` | Item 27: o SQL do ToolBus não lê arquivos do disco nem executa 2 sentenças. | — | — | Não | — |
| `ferramentas/tests/test_bridge_mcp.py` | Testes do bridge MCP: gate de plano, slug, conexão STDIO real e vínculo. | — | — | Não | — |
| `ferramentas/tests/test_calcular.py` | Testes da ferramenta 'calcular' — avaliador AST sem 'eval' (item 29). | — | — | Não | — |
| `ferramentas/tests/test_caminhos_tenant.py` | Testes da T135: filesystem e DuckDB isolados por tenant/department. | — | — | Não | — |
| `ferramentas/tests/test_catalogo.py` | Testes do catálogo único de ferramentas (T130). | — | — | Não | — |
| `ferramentas/tests/test_comm_skill.py` | Testes do stub declarado comm_skill (T138). | — | — | Não | — |
| `ferramentas/tests/test_isolamento.py` | Item 31: empresa A não lê nem altera tool REST da empresa B. | — | — | Não | — |
| `ferramentas/tests/test_mcp_presets.py` | Testes dos presets MCP. | — | — | Não | — |
| `ferramentas/tests/test_rest_egress.py` | Testes da T134 em tools REST e web: egress validado antes de qualquer HTTP. | — | — | Não | — |
| `ferramentas/tests/test_rest_tools.py` | Testes das Tools REST criadas via UI. | — | — | Não | — |
| `ferramentas/tests/test_toolbus.py` | Testes do ToolBus: registro, allowlist, execução, auditoria e sandbox. | — | — | Não | — |
| `ferramentas/tests/test_transferencia.py` | Testes da Ferramenta de Transferência (HandoffTool) — ferramentas/transferencia.py | — | — | Não | — |
| `ferramentas/tests/test_transferencia_contrato.py` | Testes do contrato da delegação multiagente via ToolBus (T150). | — | — | Não | — |
| `ferramentas/transferencia.py` | Ferramenta de Transferência (HandoffTool) — transferência entre agentes. | — | — | Não | — |
| `ferramentas/urls.py` | URLs do app Ferramentas. | — | — | Não | — |
| `ferramentas/views.py` | Views do app Ferramentas — gestao de tools REST + biblioteca de tools nativas. | — | — | Não | — |
| `ferramentas/visualizacao.py` | Geração de visualizações (tool ''gerar_visualizacao''). | — | — | Não | — |
| `harness_base_pme/__init__.py` | Pacote do projeto Harness Base PME. | — | — | Não | — |
| `harness_base_pme/ambiente.py` | Detecção do perfil de ambiente (produção vs desenvolvimento). | — | — | Não | — |
| `harness_base_pme/asgi.py` | Configuração ASGI do projeto Harness Base PME. | — | — | Não | — |
| `harness_base_pme/celery.py` | Configuração do Celery para o projeto Harness Base PME. | — | — | Não | — |
| `harness_base_pme/middleware.py` | Middlewares transversais do projeto (CSP de produção — item 25). | — | — | Não | — |
| `harness_base_pme/settings/_producao.py` | Regras de endurecimento e validação do perfil de produção (T175). | — | — | Não | — |
| `harness_base_pme/settings/base.py` | Configurações base do projeto Harness Base PME. | — | — | Não | — |
| `harness_base_pme/settings/dev.py` | Configuracao do ambiente de desenvolvimento. | — | — | Não | — |
| `harness_base_pme/settings/prod.py` | Configuração do ambiente de produção. | — | — | Não | — |
| `harness_base_pme/tests/__init__.py` | Pacote harness_base_pme/tests — importações e exports | — | — | Não | — |
| `harness_base_pme/tests/test_celery_beat.py` | Agendamentos automáticos (T174). | — | — | Não | — |
| `harness_base_pme/tests/test_compose_portas.py` | Serviços internos não publicam portas no host (T177). | — | — | Não | — |
| `harness_base_pme/tests/test_deploy_compose.py` | Janela de migrations antes do trafego (T173). | — | — | Não | — |
| `harness_base_pme/tests/test_env_e_rede.py` | Coerência de rede, '.env.example' e settings (T178). | — | — | Não | — |
| `harness_base_pme/tests/test_health.py` | Healthcheck da aplicacao (T171). | — | — | Não | — |
| `harness_base_pme/tests/test_ignore_operacional.py` | Estado de execução fora do Git e da imagem (T179). | — | — | Não | — |
| `harness_base_pme/tests/test_operacao_backup.py` | Backup, restore e rollback (T197). | — | — | Não | — |
| `harness_base_pme/tests/test_settings_prod.py` | Guard de configuração de produção (T175). | — | — | Não | — |
| `harness_base_pme/tests/test_static.py` | Estaticos servidos com DEBUG=False (T172). | — | — | Não | — |
| `harness_base_pme/tests/test_upgrade.py` | Upgrade reversível e retenção de dados (T198). | — | — | Não | — |
| `harness_base_pme/tests/test_versao.py` | Versão do release (T195). | — | — | Não | — |
| `harness_base_pme/urls.py` | Rotas raiz do projeto Harness Base PME. | — | — | Não | — |
| `harness_base_pme/versao.py` | Versão do release em fonte única (T195). | — | — | Não | — |
| `harness_base_pme/views.py` | Views de nível de projeto (fora dos apps de domínio). | — | — | Não | — |
| `harness_base_pme/wsgi.py` | Configuração WSGI do projeto Harness Base PME. | — | — | Não | — |
| `interface_no_code/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `interface_no_code/admin.py` | Admin do app interface_no_code. | — | — | Não | — |
| `interface_no_code/apps.py` | Configuração do app interface_no_code. | — | — | Não | — |
| `interface_no_code/context_processors.py` | Context processors da interface no-code. | — | — | Não | — |
| `interface_no_code/forms.py` | Forms da interface no-code (Django Forms). | — | — | Não | — |
| `interface_no_code/inbox.py` | Serviço do Inbox de aprovação humana. | — | — | Não | — |
| `interface_no_code/management/__init__.py` | Pacote interface_no_code/management — importações e exports | — | — | Não | — |
| `interface_no_code/management/commands/__init__.py` | Pacote interface_no_code/management/commands — importações e exports | — | — | Não | — |
| `interface_no_code/management/commands/seed_demo.py` | Seed de dados demo para testes de usabilidade. | — | — | Não | — |
| `interface_no_code/models.py` | Modelos da interface no-code. | — | — | Não | — |
| `interface_no_code/permissoes_ui.py` | Helpers de papel e escopo da interface no-code. | — | — | Não | — |
| `interface_no_code/presets.py` | Presets de departamento para criação rápida no organograma. | — | — | Não | — |
| `interface_no_code/services/__init__.py` | Serviços para a interface no-code. | — | — | Não | — |
| `interface_no_code/services/organograma_service.py` | Serviço de geração do Organograma PME (Equipe Digital). | — | — | Não | — |
| `interface_no_code/skills.py` | Skills reutilizáveis: hierarquia, merge, compilação e persistência. | — | — | Não | — |
| `interface_no_code/templatetags/__init__.py` | Pacote interface_no_code/templatetags — importações e exports | — | — | Não | — |
| `interface_no_code/templatetags/onboarding_tags.py` | Template tags para onboarding guiado. | — | — | Não | — |
| `interface_no_code/test_auditoria.py` | Testes da auditoria por agente (T042): custo atribuído ao agente e página. | — | — | Não | — |
| `interface_no_code/test_gestao.py` | Testes das telas de gestão: onboarding, governança, billing/motor LLM, | — | — | Não | — |
| `interface_no_code/test_organograma.py` | Testes do organograma: presets de departamento, cargo/dono no designer, | — | — | Não | — |
| `interface_no_code/test_tarefas_rotineiras.py` | Testes da tela de tarefas rotineiras (T044): criação, página e gatilhos. | — | — | Não | — |
| `interface_no_code/tests/__init__.py` | Pacote interface_no_code/tests — importações e exports | — | — | Não | — |
| `interface_no_code/tests/test_auth_rate_limit.py` | Cadastro público nasce PENDING e login/registro têm limite de tentativas (item 23). | — | — | Não | — |
| `interface_no_code/tests/test_chat_ajax.py` | Testes de T108: Endpoint AJAX de status do chat. | — | — | Não | — |
| `interface_no_code/tests/test_chat_estados_ui.py` | UI de chat por estado da sessão e polling (T161). | — | — | Não | — |
| `interface_no_code/tests/test_chat_teste.py` | Testes dos endpoints de chat teste e A2A. | — | — | Não | — |
| `interface_no_code/tests/test_chat_teste_logs.py` | Endpoint de logs do chat-teste com campos reais (T167). | — | — | Não | — |
| `interface_no_code/tests/test_configuracoes.py` | Testes da pagina de configuracoes consolidada. | — | — | Não | — |
| `interface_no_code/tests/test_continuacao_sessao.py` | Continuação de conversa após sessão concluída (T160). | — | — | Não | — |
| `interface_no_code/tests/test_e2e_chat.py` | E2E do fluxo completo do agente (T192). | — | — | Não | — |
| `interface_no_code/tests/test_equipe_views.py` | Testes das views do Gêmeo Digital (Equipe Organograma) e HTMX. | — | — | Não | — |
| `interface_no_code/tests/test_erro_no_template.py` | Exibição do erro real e sanitizado no template de chat (T164). | — | — | Não | — |
| `interface_no_code/tests/test_governance.py` | Testes do vinculo Employee <-> GovernanceLevel. | — | — | Não | — |
| `interface_no_code/tests/test_interface_flow.py` | Testes de fluxo da interface no-code (usabilidade básica). | — | — | Não | — |
| `interface_no_code/tests/test_isolamento.py` | Isolamento cross-tenant e matriz/filial demonstrado por teste negativo (T193). | — | — | Não | — |
| `interface_no_code/tests/test_organograma_service.py` | Testes para o serviço de montagem do organograma PME. | — | — | Não | — |
| `interface_no_code/tests/test_polling_subpath.py` | Polling do chat relativo ao path da instalação (T162). | — | — | Não | — |
| `interface_no_code/tests/test_rotas_chat_teste.py` | Resolução das rotas de chat-teste do designer (T166). | — | — | Não | — |
| `interface_no_code/tests/test_sanfona_trace.py` | Sanfona de trace por mensagem no chat (T165). | — | — | Não | — |
| `interface_no_code/tests/test_sanitize_chat.py` | Sanitização Markdown/HTML do chat (T163). | — | — | Não | — |
| `interface_no_code/tests/test_seed_demo.py` | Testes do seed demo: guardas de produção e isolamento de tenant (T104). | — | — | Não | — |
| `interface_no_code/tests/test_streaming.py` | Testes do Streaming SSE — interface_no_code/streaming.py | — | — | Não | — |
| `interface_no_code/tests/test_upload_conhecimento.py` | Testes do upload de conhecimento — contrato terminal INDEXED/FAILED (T144). | — | — | Não | — |
| `interface_no_code/tests/test_wizard.py` | Testes do Wizard de Criacao de Agente (4 etapas). | — | — | Não | — |
| `interface_no_code/tests/test_wizard_equipe.py` | Testes TDD para o Wizard de Contratação da Equipe Digital (PME). | — | — | Não | — |
| `interface_no_code/urls.py` | URLs da interface no-code. | — | — | Não | — |
| `interface_no_code/views/__init__.py` | Pacote de views da interface no-code: re-exporta módulos para compatibilidade. | — | — | Não | — |
| `interface_no_code/views/sequence.py` | Views de UX sequencial. | — | — | Não | — |
| `interface_no_code/views_billing.py` | Views de billing, motor LLM e BYOK (Super Admin do tenant). | — | — | Não | — |
| `interface_no_code/views_conhecimento.py` | Views da base de conhecimento RAG em camadas (empresa/departamento/agente). | — | — | Não | — |
| `manage.py` | Ponto de entrada da linha de comando do projeto Harness Base PME. | — | — | Não | — |
| `mcp_hub/__init__.py` | App MCP Hub — Marketplace de conectores MCP plug-and-play. | — | — | Não | — |
| `mcp_hub/admin.py` | Admin do MCP Hub. | — | — | Não | — |
| `mcp_hub/apps.py` | Configuração do app mcp_hub (Django AppConfig) | — | — | Não | — |
| `mcp_hub/forms.py` | Forms do MCP Hub. | — | — | Não | — |
| `mcp_hub/management/__init__.py` | Pacote mcp_hub/management — importações e exports | — | — | Não | — |
| `mcp_hub/management/commands/__init__.py` | Pacote mcp_hub/management/commands — importações e exports | — | — | Não | — |
| `mcp_hub/services/__init__.py` | Pacote mcp_hub/services — importações e exports | — | — | Não | — |
| `mcp_hub/services/bridge.py` | Compatibilidade: reexporta o bridge MCP canônico. | — | — | Não | — |
| `mcp_hub/services/connector.py` | Conector MCP: integra o barramento de ferramentas a servidores MCP. | — | — | Não | — |
| `mcp_hub/services/credentials.py` | Servico de credenciais MCP via Vault. | — | — | Não | — |
| `mcp_hub/signals.py` | Signals do MCP Hub — auto-instalacao de presets system_base. | — | — | Não | — |
| `mcp_hub/tests/__init__.py` | Pacote mcp_hub/tests — importações e exports | — | — | Não | — |
| `mcp_hub/tests/test_activation_log.py` | Testes do model McpActivationLog. | — | — | Não | — |
| `mcp_hub/tests/test_copilot.py` | Testes do copilot na view mcp_lista. | — | — | Não | — |
| `mcp_hub/tests/test_isolamento.py` | Item 31: empresa A não lê nem altera conector MCP da empresa B. | — | — | Não | — |
| `mcp_hub/tests/test_models.py` | Testes dos modelos MCP Hub (McpPreset, McpServerConnector). | — | — | Não | — |
| `mcp_hub/tests/test_obtention_url.py` | Testes de obtention_url no template mcp_ativar. | — | — | Não | — |
| `mcp_hub/tests/test_seguranca_stdio.py` | Testes da T133 + item 18 (preset-only): MCP STDIO restrito a presets aprovados. | — | — | Não | — |
| `mcp_hub/tests/test_services.py` | Testes dos servicos MCP Hub (credentials + OAuth refresh). | — | — | Não | — |
| `mcp_hub/tests/test_views.py` | Testes das views MCP Hub. | — | — | Não | — |
| `mcp_hub/urls.py` | URLs do MCP Hub. | — | — | Não | — |
| `mcp_hub/views.py` | Views do MCP Hub — gestao de servidores MCP. | — | — | Não | — |
| `memoria/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `memoria/admin.py` | Admin do app memoria. | — | — | Não | — |
| `memoria/apps.py` | Configuração do app memoria. | — | — | Não | — |
| `memoria/models.py` | Modelos de memória episódica e RAG do Harness Base PME. | — | — | Não | — |
| `memoria/rag.py` | Serviço de RAG do agente (Agentic RAG). | — | — | Não | — |
| `multi_tenant/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `multi_tenant/admin.py` | Admin do app multi_tenant. | — | — | Não | — |
| `multi_tenant/apps.py` | Configuração do app multi_tenant. | — | — | Não | — |
| `multi_tenant/onboarding.py` | Provisionamento mínimo de um tenant (onboarding interno, T180). | — | — | Não | — |
| `multi_tenant/papeis.py` | Matriz de papéis e capacidades da PME (T115). | — | — | Não | — |
| `multi_tenant/test_onboarding.py` | Onboarding interno e catálogo de planos (T180). | — | — | Não | — |
| `observabilidade/__init__.py` | Pacote observabilidade — importações e exports | — | — | Não | — |
| `observabilidade/apps.py` | App de observabilidade LLM — instrumentacao, compliance e dashboard. | — | — | Não | — |
| `observabilidade/callback_roteador.py` | Callback para instrumentacao do RoteadorLLM (httpx direto). | — | — | Não | — |
| `observabilidade/dashboard.py` | Dashboard de observabilidade — views para embed do Phoenix. | — | — | Não | — |
| `observabilidade/instrumentador.py` | Instrumentacao OpenTelemetry + OpenInference para observabilidade LLM. | — | — | Não | — |
| `observabilidade/management/__init__.py` | Pacote observabilidade/management — importações e exports | — | — | Não | — |
| `observabilidade/management/commands/__init__.py` | Pacote observabilidade/management/commands — importações e exports | — | — | Não | — |
| `observabilidade/management/commands/compliance_run.py` | Management command: rotinas periódicas de conformidade LGPD + PL 2338. | — | — | Não | — |
| `observabilidade/tasks.py` | Tasks Celery de observabilidade e conformidade (LGPD + PL 2338). | — | — | Não | — |
| `observabilidade/tests/__init__.py` | Pacote observabilidade/tests — importações e exports | — | — | Não | — |
| `observabilidade/tests/test_callback_roteador.py` | Testes de observabilidade: callback roteador | — | — | Não | — |
| `observabilidade/tests/test_compliance.py` | Testes de observabilidade: compliance | — | — | Não | — |
| `observabilidade/tests/test_instrumentador.py` | Testes de observabilidade: instrumentador | — | — | Não | — |
| `observabilidade/tests/test_log_io_sem_conteudo_em_producao.py` | Item 32: log de INPUT/OUTPUT não expõe o texto da conversa (LGPD). | — | — | Não | — |
| `observabilidade/tests/test_observabilidade_ativa.py` | Observabilidade ativa e auditável (T182). | — | — | Não | — |
| `observabilidade/tests/test_retencao_tenant.py` | Retencao estritamente por tenant (T181). | — | — | Não | — |
| `observabilidade/urls.py` | Rotas de observabilidade LLM (T182). | — | — | Não | — |
| `permissoes/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `permissoes/apps.py` | Configuração do app permissoes. | — | — | Não | — |
| `permissoes/auditoria.py` | Auditoria de sessões, decisões e eventos de segurança. | — | — | Não | — |
| `permissoes/filtro_saida.py` | Filtro de saída (egress) da sandbox e das integrações (T134). | — | — | Não | — |
| `permissoes/interceptador.py` | Interceptador de permissões do zero-trust. | — | — | Não | — |
| `permissoes/mcp_stdio.py` | Validação de comandos MCP STDIO e isolamento de ambiente do subprocesso (T133). | — | — | Não | — |
| `permissoes/models.py` | Modelos de segurança, sandbox e auditoria. | — | — | Não | — |
| `permissoes/sandbox.py` | Gateway único de execução externa em sandbox descartável (zero-trust) — T136. | — | — | Não | — |
| `permissoes/tasks.py` | Tasks Celery do app permissões — ciclo de vida de sandbox (T136). | — | — | Não | — |
| `permissoes/tests/__init__.py` | Pacote permissoes/tests — importações e exports | — | — | Não | — |
| `permissoes/tests/test_filtro_egress.py` | Testes da T134: filtro de egress anti-SSRF (REST, MCP, A2A, web). | — | — | Não | — |
| `permissoes/tests/test_sandbox_runtime.py` | Testes da T136: sandbox real integrado ao runtime (gateway único). | — | — | Não | — |
| `permissoes/throttle.py` | Limite de tentativas por IP (login e registro) — item 23 da auditoria 2.0. | — | — | Não | — |
| `plugin/__init__.py` | Pacote plugin — importações e exports | — | — | Não | — |
| `plugin/admin.py` | Admin do app plugin. | — | — | Não | — |
| `plugin/apps.py` | Configuração do app plugin (Django AppConfig) | — | — | Não | — |
| `plugin/instalados/__init__.py` | Pacote plugin/instalados — importações e exports | — | — | Não | — |
| `plugin/management/__init__.py` | Pacote plugin/management — importações e exports | — | — | Não | — |
| `plugin/management/commands/__init__.py` | Pacote plugin/management/commands — importações e exports | — | — | Não | — |
| `plugin/management/commands/seed_plugin_presets.py` | Seed command para presets de plugins nativos. | — | — | Não | — |
| `plugin/models.py` | Modelos do app plugin | — | — | Não | — |
| `plugin/nativos/__init__.py` | Pacote plugin/nativos — importações e exports | — | — | Não | — |
| `plugin/nativos/data_scientist/__init__.py` | Pacote plugin/nativos/data_scientist — importações e exports | — | — | Não | — |
| `plugin/nativos/data_scientist/sandbox/__init__.py` | Pacote plugin/nativos/data_scientist/sandbox — importações e exports | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/__init__.py` | Pacote plugin/nativos/data_scientist/tests — importações e exports | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/conftest.py` | Conftest para testes do plugin data-scientist. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_anonymizer.py` | Testes para tratamento/anonymizer.py — anonimização LGPD. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_cleaner.py` | Testes para tratamento/cleaner.py — limpeza e normalização de dados. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_executar_codigo_sandbox.py` | Testes da tool ''executar_codigo_sandbox'': delegação fail-closed (T136). | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_patterns.py` | Testes para tratamento/patterns.py — detecção de tipos, PII e formatos. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_pipeline.py` | Testes para tratamento/pipeline.py — orquestração do pipeline. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_preparador.py` | Testes para tratamento/preparador.py — resumo natural para LLM. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_profiler.py` | Testes para tratamento/profiler.py — perfil de qualidade dos dados. | — | — | Não | — |
| `plugin/nativos/data_scientist/tests/test_sql_seguro.py` | Item 27: identificadores SQL validados e citados no DuckDB. | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/__init__.py` | Pacote plugin/nativos/data_scientist/tools — importações e exports | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/anonimizar_dados.py` | Tool: anonimizar_dados — anonimização de PII conforme LGPD. | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/executar_codigo_sandbox.py` | Tool: executar_codigo_sandbox — executa Python no sandbox do runtime (T136). | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/ingestir_dados.py` | Tool: ingestir_dados — importa CSV/Parquet/JSON para DuckDB. | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/limpar_dados.py` | Tool: limpar_dados — limpeza (dedup, tipos, nulos). | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/perfilar_dados.py` | Tool: perfilar_dados — profile de qualidade de dados. | — | — | Não | — |
| `plugin/nativos/data_scientist/tools/preparar_dados.py` | Tool: preparar_dados — gera resumo natural para o agente LLM. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/__init__.py` | Camada de tratamento de dados do plugin data-scientist. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/anonymizer.py` | Anonymizer — detecção e anonimização de PII conforme LGPD. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/cleaner.py` | Cleaner — limpeza e normalização de dados no DuckDB. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/patterns.py` | Padrões regex para detecção de tipos de dados, PII e formatos. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/pipeline.py` | PipelineTratamento — orquestra as 4 etapas de tratamento de dados. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/preparador.py` | PreparadorDados — gera resumo natural de tabelas para o agente LLM. | — | — | Não | — |
| `plugin/nativos/data_scientist/tratamento/profiler.py` | Profiler de dados — gera relatório de qualidade de tabelas DuckDB. | — | — | Não | — |
| `plugin/services/__init__.py` | Serviços do app plugin. | — | — | Não | — |
| `plugin/services/claude_adapter.py` | Adapter para parsear plugins no formato Claude Code. | — | — | Não | — |
| `plugin/services/plugin_loader.py` | PluginLoader — carrega tools de qualquer plugin via manifest/DB. | — | — | Não | — |
| `plugin/services/plugin_registry.py` | Servico de registro e gerenciamento de plugins. | — | — | Não | — |
| `plugin/templatetags/plugin_tags.py` | Template tags personalizadas do app plugin. | — | — | Não | — |
| `plugin/tests/__init__.py` | Testes do app plugin. | — | — | Não | — |
| `plugin/tests/test_adapter.py` | Testes para ClaudeCodeAdapter. | — | — | Não | — |
| `plugin/tests/test_isolamento.py` | Item 31: empresa A não lê nem altera ativação de plugin da empresa B. | — | — | Não | — |
| `plugin/tests/test_models.py` | Testes para models do app plugin. | — | — | Não | — |
| `plugin/tests/test_plugin_tags.py` | Item 28: os filtros de JSON do plugin não devolvem HTML confiável. | — | — | Não | — |
| `plugin/urls.py` | URLs da biblioteca de plugins. | — | — | Não | — |
| `plugin/views.py` | Views da biblioteca de plugins — marketplace de plugins. | — | — | Não | — |
| `rag/__init__.py` | Pacote rag — importações e exports | — | — | Não | — |
| `rag/admin.py` | Admin do app RAG: gestão de documentos e consultas. | — | — | Não | — |
| `rag/agregador.py` | Agregação map-reduce sem LLM do snapshot de entidades e relações. | — | — | Não | — |
| `rag/amostragem.py` | Amostragem semântica para extração de schema. | — | — | Não | — |
| `rag/apps.py` | Configuração do app rag. | — | — | Não | — |
| `rag/backend_vetorial.py` | Seletor de backend vetorial (item 5 da auditoria 2.0). | — | — | Não | — |
| `rag/chunks.py` | Divisao de texto em chunks com tamanho e overlap configuraveis. | — | — | Não | — |
| `rag/config.py` | Configuração do motor de RAG híbrido. | — | — | Não | — |
| `rag/conftest.py` | Fixtures compartilhadas para os testes do app rag. | — | — | Não | — |
| `rag/embeddings.py` | Embeddings via fastembed (ONNX local) ou APIs de mercado. | — | — | Não | — |
| `rag/erros.py` | Excecoes e utilitarios de erro do modulo RAG. | — | — | Não | — |
| `rag/extracao.py` | Extração de entidades e relações por chunk via LLM com schema estrito. | — | — | Não | — |
| `rag/geracao.py` | Geração: augmentation (vetor + grafo → prompt) e resposta via roteador. | — | — | Não | — |
| `rag/leitura.py` | Leitura de arquivos multi-formato para markdown. | — | — | Não | — |
| `rag/llm.py` | Acesso ao LLM exclusivamente via roteador de provedores do Harness. | — | — | Não | — |
| `rag/management/__init__.py` | Pacote rag/management — importações e exports | — | — | Não | — |
| `rag/management/commands/__init__.py` | Pacote rag/management/commands — importações e exports | — | — | Não | — |
| `rag/models.py` | Modelos do app de RAG híbrido (vetor + grafo) do Harness Base PME. | — | — | Não | — |
| `rag/pipeline.py` | Pipeline de indexacao do app RAG. | — | — | Não | — |
| `rag/recuperador.py` | Recuperacao vetorial top-k por escopo (departamento) e em uniao de camadas. | — | — | Não | — |
| `rag/schema.py` | Schema ontológico: extração de tipos de entidade/relação via LLM. | — | — | Não | — |
| `rag/servico.py` | Serviço público do app RAG: recuperação híbrida e debug por etapa. | — | — | Não | — |
| `rag/tasks.py` | Tasks Celery do app RAG — recuperação de PENDING órfãos (T144). | — | — | Não | — |
| `rag/tests/conftest.py` | Fixtures dos testes de RAG (isolamento do banco de embeddings). | — | — | Não | — |
| `rag/tests/test_backend_vetorial.py` | Seletor de backend vetorial e dimensão do ChromaDB (itens 5 e 6). | — | — | Não | — |
| `rag/tests/test_camadas.py` | Testes do RAG em camadas (empresa/departamento/agente) e da união de escopos. | — | — | Não | — |
| `rag/tests/test_dimensao_modelo.py` | Testes de dimensão e modelo de embeddings por tenant (T142). | — | — | Não | — |
| `rag/tests/test_ingestao.py` | Testes de ingestão: leitura de arquivos e fatiamento em chunks. | — | — | Não | — |
| `rag/tests/test_isolamento.py` | Testes de isolamento cross-department na recuperação (vetor e grafo). | — | — | Não | — |
| `rag/tests/test_isolamento_tenant.py` | Isolamento de cache e busca de embeddings entre PMEs (T143, P0). | — | — | Não | — |
| `rag/tests/test_models.py` | Testes dos models do app RAG (escopo por departamento). | — | — | Não | — |
| `rag/views.py` | Views do app rag | — | — | Não | — |
| `scripts/lint_ratchet.py` | Ratchet de lint: a dívida estática pode diminuir, nunca aumentar (T191). | — | — | Não | — |
| `skills/__init__.py` | Pacote skills — importações e exports | — | — | Não | — |
| `skills/admin.py` | Admin da app skills. | — | — | Não | — |
| `skills/catalogo.py` | Catálogo de Agentes — marketplace de templates de agentes. | — | — | Não | — |
| `skills/management/__init__.py` | Pacote skills/management — importações e exports | — | — | Não | — |
| `skills/management/commands/__init__.py` | Pacote skills/management/commands — importações e exports | — | — | Não | — |
| `skills/management/commands/seed_system_skills.py` | Comando para criar skills de sistema (skill-creator e skill-analyzer). | — | — | Não | — |
| `skills/tests/__init__.py` | Pacote skills/tests — importações e exports | — | — | Não | — |
| `skills/tests/test_analyzer.py` | Testes para o Skill Analyzer. | — | — | Não | — |
| `skills/tests/test_catalogo.py` | Testes do Catálogo de Agentes — skills/catalogo.py | — | — | Não | — |
| `skills/tests/test_creator.py` | Testes para o Skill Creator. | — | — | Não | — |
| `skills/tests/test_isolamento.py` | Item 31: empresa A não lê nem altera skills da empresa B. | — | — | Não | — |
| `skills/tests/test_skill_wizard.py` | Testes do Wizard Creator de Skills (3 passos). | — | — | Não | — |
| `skills/tests/test_skills.py` | Testes do sistema de skills reutilizáveis. | — | — | Não | — |
| `skills/urls.py` | URLs da app skills. | — | — | Não | — |
| `skills/views.py` | Views CRUD para skills reutilizáveis do catálogo. | — | — | Não | — |
| `super_admin/__init__.py` | Pacote super_admin — importações e exports | — | — | Não | — |
| `super_admin/tests/__init__.py` | Tests do app super_admin. | — | — | Não | — |
| `super_admin/urls.py` | URLs do app super_admin. | — | — | Não | — |
| `super_admin/views.py` | Views do app super_admin. | — | — | Não | — |
| `verificacao/__init__.py` | App Harness Base PME. | — | — | Não | — |
| `verificacao/admin.py` | Admin do app verificacao. | — | — | Não | — |
| `verificacao/apps.py` | Configuração do app verificacao. | — | — | Não | — |
| `verificacao/models.py` | Modelos do app verificacao. | — | — | Não | — |
| `verificacao/servico.py` | Serviço de verificação com injeção de feedback de falha. | — | — | Não | — |
| `verificacao/verificadores.py` | Verificadores de artefatos gerados pelo agente. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/services/__init__.py` | Serviços de integração do domínio de recuperação do Harness. | — | — | Não | — |
| `rag/services/backend_epochdb.py` | Fronteira do Harness para uma instância EpochDB de tenant e namespace. | — | — | Não | — |
| `rag/services/embedder_proxy.py` | Embedder HTTP do EpochDB, mediado pelo aplicativo e com contexto por tarefa. | — | — | Não | — |
| `rag/services/escopo_epochdb.py` | Resolução segura das fontes e namespaces de recuperação do EpochDB. | — | — | Não | — |
| `rag/services/recuperador_epochdb.py` | Orquestra a recuperação vetorial e de grafo entre namespaces EpochDB. | — | — | Não | — |
| `rag/tests/test_backend_epochdb.py` | Testes do repositório RAG sobre EpochDB real e namespaces isolados. | — | — | Não | — |
| `rag/tests/test_contrato_epochdb_upstream.py` | Contrato mínimo exigido do EpochDB pelo backend do Harness. | — | — | Não | — |
| `rag/tests/test_embedder_remoto.py` | Testes do contrato HTTP usado pelo embedder remoto do EpochDB. | — | — | Não | — |
| `rag/tests/test_escopo_epochdb.py` | Testes das fontes de recuperação e namespaces do EpochDB. | — | — | Não | — |
| `rag/tests/test_recuperador_epochdb.py` | Testes do orquestrador de recuperação por namespace EpochDB. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/contracts.py` | Contratos da fronteira RAG: fachada ''BackendRAG'' e erros de transporte. | — | — | Não | — |
| `rag/services/cliente_epochdb.py` | Cliente HTTP remoto do serviço EpochDB, isolado por ''X-Tenant''. | — | — | Não | — |
| `rag/tests/test_cliente_epochdb.py` | Testes do cliente remoto do EpochDB: X-Tenant, erros e retry. | — | — | Não | — |
| `rag/tests/test_contrato_backend.py` | Contrato ''BackendRAG'' nos dois modos: escrita, busca, dimensão e fingerprint. | — | — | Não | — |
| `rag/tests/test_contrato_backend_rag.py` | Testes do contrato BackendRAG e dos erros de transporte da fachada. | — | — | Não | — |
| `rag/tests/test_fachada_imports.py` | Teste de vazamento: só a fachada 'rag/services/' fala com os stores. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/tests/test_views_internal.py` | Testes da view interna ''POST /internal/embed/'' (contrato do embedder proxy). | — | — | Não | — |
| `rag/urls.py` | Rotas internas do app RAG — expostas só na rede interna do Compose. | — | — | Não | — |
| `rag/views_internal.py` | View interna ''POST /internal/embed/'': embedder proxy do EpochDB (M04). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/management/commands/epochdb_server.py` | Sobe o serviço EpochDB multi-tenant (rede interna; porta não publicada). | — | — | Não | — |
| `rag/services/servidor_multitenant.py` | Servidor multi-tenant do EpochDB: X-Tenant, allowlist ORM e registry de instâncias. | — | — | Não | — |
| `rag/tests/test_comando_epochdb_server.py` | Testes do comando ''epochdb_server'': validação de config e ciclo de vida. | — | — | Não | — |
| `rag/tests/test_matriz_isolamento_epochdb.py` | Matriz de isolamento do EpochDB: dois tenants, agentes, sessões e camadas. | — | — | Não | — |
| `rag/tests/test_purge_tenant.py` | Testes do purge por tenant (M07/LGPD): remove só o tenant alvo, idempotente. | — | — | Não | — |
| `rag/tests/test_servidor_multitenant.py` | Testes do servidor multi-tenant do EpochDB: X-Tenant, allowlist e rotas. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/services/politica_modelos.py` | Política corporativa fail-closed de processamento externo do RAG (RF-11/RN-02). | — | — | Não | — |
| `rag/tests/test_politica_modelos.py` | Testes da política fail-closed de processamento externo (RF-11/RN-02). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/extrator_grafo.py` | Extrator de grafo separado do embedder (RN-10, RF-12). | — | — | Não | — |
| `rag/tests/test_extrator_grafo.py` | Testes do extrator de grafo separado do embedder (T009, RN-10/RF-12). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/tests/test_e2e_embed_local.py` | E2E de embeddings B2 com modelo local (T020). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/tests/test_e2e_embed_gemini.py` | E2E de embeddings B2 com Gemini governado (T021). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/tests/test_config_rag_politica.py` | Configuração RAG: política corporativa efetiva e modelo Gemini (T022). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/services/fachada_vetorial_epochdb.py` | Adaptador EpochDB do contrato ''BaseVetorial'' (T023/D-09). | — | — | Não | — |
| `rag/tests/test_fachada_vetorial_epochdb.py` | Fachada vetorial EpochDB atrás da flag ''RAG_BACKEND=epochdb'' (T023/D-09). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/services/auditoria_rag.py` | Auditoria e observabilidade da recuperação RAG (T025). | — | — | Não | — |
| `rag/services/avaliacao.py` | Avaliação offline da recuperação EpochDB com corpus versionado (T024). | — | — | Não | — |
| `rag/tests/test_auditoria_rag.py` | Auditoria e observabilidade da recuperação RAG (T025). | — | — | Não | — |
| `rag/tests/test_avaliacao_epochdb.py` | Avaliação offline da recuperação EpochDB (T024). | — | — | Não | — |
| `rag/tests/test_matriz_controles.py` | Matriz de controles e evidências do RAG (T026). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `rag/services/grafo_epochdb.py` | Consulta de grafo via ''multi_hop''/KG do EpochDB (T030). | — | — | Não | — |
| `rag/tests/test_grafo_epochdb.py` | Consulta de grafo via ''multi_hop''/KG do EpochDB (T030). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `a2a_hub/services/descoberta.py` | Descoberta automática de Agent Cards, circuit breaker e retry para A2A. | — | — | Não | — |
| `agente_runtime/grafo/nodes/decidir_reflexivo.py` | DecidirReflexivoNode: Roteamento condicional para o blueprint reflexivo. | — | — | Não | — |
| `agente_runtime/grafo/nodes/reflexao_node.py` | ReflexaoNode: Avalia a resposta final do agente e pede auto-correção quando necessário. | — | — | Não | — |
| `agente_runtime/grafo/politica_guardrails.py` | Guardrails da Política de IA aplicados em tempo real no ciclo ReAct. | — | — | Não | — |
| `agente_runtime/tests/test_correcoes_reversa.py` | Testes TDD para correções da revisão Reversa (fase 5). | — | — | Não | — |
| `agente_runtime/tests/test_politica_guardrails.py` | Testes unitários puros dos guardrails da Política de IA. | — | — | Não | — |
| `anonimizacao/__init__.py` | App isolado de anonimização de dados pessoais (PII) e conformidade LGPD. | — | — | Não | — |
| `anonimizacao/apps.py` | Configuração do app anonimizacao (Django AppConfig) | — | — | Não | — |
| `anonimizacao/models.py` | Modelos do app de anonimização LGPD. | — | — | Não | — |
| `anonimizacao/services/__init__.py` | Pacote anonimizacao/services — importações e exports | — | — | Não | — |
| `anonimizacao/services/anonimizador.py` | Anonimização de dados pessoais para LGPD. | — | — | Não | — |
| `anonimizacao/services/pii_detector.py` | Detecção de dados pessoais sensíveis (PII) conforme LGPD Art. 11. | — | — | Não | — |
| `anonimizacao/tests/__init__.py` | Pacote anonimizacao/tests — importações e exports | — | — | Não | — |
| `anonimizacao/tests/test_anonimizador.py` | Testes do anonimizador LLM e Log. | — | — | Não | — |
| `anonimizacao/tests/test_pii_detector.py` | Testes do detetor de PII (LGPD Art. 11). | — | — | Não | — |
| `anonimizacao/urls.py` | URLs do app de anonimização LGPD. | — | — | Não | — |
| `interface_no_code/services/politica_ia.py` | Service da Política de IA: etapas do fluxo guiado, geração da minuta padrão, | — | — | Não | — |
| `interface_no_code/tests/test_politica_ia.py` | Testes do service e modelo da Política de IA. | — | — | Não | — |
| `interface_no_code/views/compliance.py` | Views de conformidade LGPD: acesso, correção, eliminação, portabilidade. | — | — | Não | — |
| `interface_no_code/views_ia.py` | Views do fluxo guiado de criação/revisão da Política de IA. | — | — | Não | — |
| `mcp_hub/services/health_check.py` | Health check automático e circuit breaker para servidores MCP. | — | — | Não | — |
| `permissoes/sandbox_microvm.py` | Provedor de microVM local e descartável para execução de código de agentes. | — | — | Não | — |
| `permissoes/sandbox_vm.py` | Provedor de sandbox baseado em máquina virtual remota via SSH. | — | — | Não | — |
| `permissoes/tests/test_sandbox_vm.py` | Testes TDD do provedor VM da sandbox (máquina virtual remota via SSH). | — | — | Não | — |
| `plugin/services/manifest_validator.py` | Validador de manifest de plugins. | — | — | Não | — |
| `scripts/benchmark_rag.py` | Benchmark de precisão e performance do RAG (EpochDB + Vetor + Grafo). | — | — | Não | — |
| `scripts/benchmark_rag_antes.py` | Benchmark RAG — ESTADO ANTES (Legacy, sem melhorias). | — | — | Não | — |
| `scripts/comparativo_benchmark.py` | Comparativo final — Benchmark RAG ANTES vs DEPOIS. | — | — | Não | — |
| `super_admin/middleware.py` | Middleware que redireciona para o primeiro acesso quando nenhum super user existe. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/seguranca_input.py` | Guardrails de segurança de entrada do agente. | — | — | Não | — |
| `agente_runtime/tests/test_seguranca_input.py` | Testes dos guardrails de segurança de entrada do agente. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `plugin/tests/test_importar.py` | Testes para a view de importacao de plugins (plugin:plugin_importar). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/nodes/decidir_paralelo.py` | DecidirParaleloNode: Roteamento condicional para blueprint com paralelismo. | — | — | Não | — |
| `agente_runtime/grafo/nodes/parallel_node.py` | ParallelNode: gateway de execução paralela de agentes. | — | — | Não | — |
| `agente_runtime/grafo/nodes/verificacao_proativa_node.py` | VerificacaoProativaNode: verificação proativa entre turnos do loop ReAct. | — | — | Não | — |
| `verificacao/servico_proativo.py` | Serviço de verificação proativa de sessões de agente. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/tests/test_paralelo.py` | Testes para os nós de execução paralela de agentes. | — | — | Não | — |
| `verificacao/tests/__init__.py` | Pacote verificacao/tests — importações e exports | — | — | Não | — |
| `verificacao/tests/test_servico_proativo.py` | Testes para os verificadores proativos (qualidade, PII, custo, compliance) | — | — | Não | — |

## Cobertura Completa (sync automático)

| `a2a/servico.py` | Servidor/cliente A2A e registro de AgentCards (stub). | — | — | Não | — |
| `agente_runtime/grafos/react_loop.py` | React loop blueprint (stub). | — | — | Não | — |
| `agente_runtime/grafos/registry.py` | Registry de blueprints (stub). | — | — | Não | — |
| `agente_runtime/nos/__init__.py` | Nós determinísticos de gate de aprovação e verificação (stub). | — | — | Não | — |
| `ferramentas/chain_tools.py` | ToolBus LangChain (stub). | — | — | Não | — |
| `observabilidade/avaliacao.py` | Avaliação contínua (LLM-as-Judge) (stub). | — | — | Não | — |
| `observabilidade/guardrails.py` | Guardrails de entrada/saída + identidade por agente (stub). | — | — | Não | — |
| `observabilidade/paineis.py` | Painéis a partir do event store (stub). | — | — | Não | — |
| `observabilidade/traco.py` | Rastreio replayável por sessão (stub). | — | — | Não | — |
| `plugin/tests/test_integration.py` | Testes de integração para o sistema de plugins (feature 007). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `a2a/__init__.py` | App 'a2a' — protocolo Agent-to-Agent (A2A). | — | — | Não | — |
| `a2a/apps.py` | Configuracao do app 'a2a'. | — | — | Não | — |
| `agente_runtime/grafos/geracao_loop.py` | Blueprint 'geracao_loop' (stub). | — | — | Não | — |
| `agente_runtime/grafos/spec_loop.py` | Blueprint 'spec_loop' (stub). | — | — | Não | — |
| `agente_runtime/grafos/vision_loop.py` | Blueprint 'vision_loop' (stub). | — | — | Não | — |
| `agente_runtime/tests/test_fase1_kits.py` | Testes Fase 1: determinismo, kit espec_loop, allowlist, verificacao em loop. | — | — | Não | — |
| `agente_runtime/vida.py` | Ativacao do analista de dados no ciclo de vida (provisionamento com custo). | — | — | Não | — |
| `analise/__init__.py` | App 'analise' — engine DuckDB embedded para analise de dados. | — | — | Não | — |
| `analise/apps.py` | Configuração do app 'analise' (DuckDB embedded). | — | — | Não | — |
| `analise/duckdb_engine.py` | Engine DuckDB embedded para analise de dados. | — | — | Não | — |
| `analise/ferramentas.py` | Tool 'analise_sql' (read-only, sandbox, isolamento por tenant, auditada). | — | — | Não | — |
| `analise/ingestao.py` | Ingestão de uploads (CSV/Parquet/Excel) no DuckDB. | — | — | Não | — |
| `analise/snapshots.py` | Snapshot read-only do Postgres → Parquet. | — | — | Não | — |
| `ferramentas/tests/test_mcp_validation.py` | Testes de validacao de conexao MCP. | — | — | Não | — |
| `interface_no_code/views_mcp.py` | Views MCP — incluido endpoint AJAX de teste de conexao. | — | — | Não | — |
| `skills/dsh_adapter.py` | Adapter DSH — importa skill/plugin DSH como Skill + AgentSkill. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `a2a_hub/tests/test_politica_a2a.py` | Testes do enforcement da Política de IA em ''delegar_tarefa'' (A2A). | — | — | Não | — |
| `interface_no_code/tests/test_canvas_politica_ia.py` | Testes do canvas único da Política de IA ('PoliticaIADetalheView'). | — | — | Não | — |
| `plugin/tests/test_politica_plugin.py` | Testes do enforcement da Política de IA nas views de plugins. | — | — | Não | — |
| `skills/tests/test_politica_skill.py` | Testes do enforcement da Política de IA na criação/importação de skills. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/middleware.py` | Gate da Política de IA na interface. | — | — | Não | — |
| `interface_no_code/tests/test_gate_politica_ia.py` | Testes do gate da Política de IA (''PoliticaIAGateMiddleware''). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `ferramentas/nativos/tier3/ler_xml_nf_e.py` | Tool nativa: ler_xml_nf_e - Extrai campos principais de XML de NF-e/NFC-e. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/services/anonimizacao.py` | Anonimização de dados pessoais antes de enviar para modelos LLM. | — | — | Não | — |
| `agente_runtime/tests/test_anonimizacao_pii.py` | Testes TDD para anonimização de dados pessoais antes de enviar para modelos LLM. | — | — | Não | — |
| `interface_no_code/tests/test_email_config.py` | Testes TDD para configuração de provedores de email por tenant. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/tests/test_isolamento_departamento.py` | Testes TDD para isolamento de tarefas dos agentes por departamento. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/tests/test_email_config_views.py` | Testes TDD para a view de gestão de configurações de email por usuário. | — | — | Não | — |
| `interface_no_code/views_email_config.py` | Views para configuração de provedores de email (IMAP/SMTP) por usuário humano. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/tests/test_dashboard_tarefas.py` | Testes TDD para o dashboard de tarefas dos agentes por departamento. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/templatetags/dashboard_tags.py` | Template tags customizadas para o dashboard de tarefas. | — | — | Não | — |
| `interface_no_code/tests/test_calendario_visual.py` | Testes TDD para o dashboard de tarefas com calendário visual estilo Google Calendar. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/services/polling_email.py` | Serviço de polling IMAP para disparar tarefas rotineiras por e-mail. | — | — | Não | — |
| `agente_runtime/tests/test_polling_email.py` | Testes TDD para o serviço de polling IMAP de tarefas rotineiras. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/services/polling_email_task.py` | Task Celery de polling IMAP para disparar tarefas rotineiras por e-mail. | — | — | Não | — |
| `agente_runtime/tests/test_polling_email_task.py` | Testes TDD para a task Celery de polling IMAP. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/services/memoria_sessao.py` | Gestão de memória de curto prazo para sessões de agente. | — | — | Não | — |
| `agente_runtime/tests/test_memoria_curto_prazo.py` | Testes TDD para gestão de contexto de curto prazo com compactação automática. | — | — | Não | — |
| `agente_runtime/tests/test_memoria_curto_prazo_integracao.py` | Testes de integração: compactação de contexto aplicada no runtime do agente. | — | — | Não | — |
| `agente_runtime/tests/test_subagente_recursivo.py` | Testes TDD para sub-agente recursivo (encadeamento de sessões). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/services/cache_llm.py` | Cache de LLM por similaridade de prompt. | — | — | Não | — |
| `agente_runtime/tests/test_cache_llm.py` | Testes TDD para cache de LLM por similaridade de prompt. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/services/notificacao_email.py` | Notificações de e-mail para falhas de tarefas rotineiras. | — | — | Não | — |
| `agente_runtime/tests/test_notificacao_email.py` | Testes TDD para notificações de falha por e-mail em tarefas rotineiras. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/nodes/anonimizacao_node.py` | Nó de anonimização PII para o grafo ReAct. | — | — | Não | — |
| `agente_runtime/tests/test_anonimizacao_grafo.py` | Testes TDD para anonimização no grafo React. | — | — | Não | — |
| `agente_runtime/tests/test_anonimizacao_pii_completa.py` | Testes TDD para anonimização de dados pessoais antes de enviar para LLMs externos. | — | — | Não | — |
| `agente_runtime/tests/test_checkpointer_postgres.py` | Testes TDD para o checkpointer durável do LangGraph usando exclusivamente PostgreSQL. | — | — | Não | — |
| `billing_byok/services/criptografia.py` | Criptografia simétrica de chaves de API armazenadas no banco PostgreSQL. | — | — | Não | — |
| `billing_byok/tests/test_chave_banco.py` | Testes de resolução de chave de API do banco cifrado sem Vault. | — | — | Não | — |
| `billing_byok/tests/test_criptografia.py` | Testes de unidade do utilitário de criptografia de chaves de API no banco. | — | — | Não | — |
| `billing_byok/tests/test_form_chave_cifrada.py` | Teste de salvamento de chave cifrada via ModeloLLMForm. | — | — | Não | — |
| `billing_byok/tests/test_provedor_magalu.py` | Testes do provedor Magalu Cloud no RoteadorLLM. | — | — | Não | — |
| `billing_byok/tests/test_servico_modelos_magalu.py` | Teste de instanciação de chat model LangChain para o provedor Magalu. | — | — | Não | — |
| `ferramentas/services/__init__.py` | Serviços de negócio do app ferramentas. | — | — | Não | — |
| `ferramentas/services/file_lock.py` | Lock exclusivo por caminho de arquivo para prevenir TOCTOU e concorrência. | — | — | Não | — |
| `ferramentas/services/rate_limit.py` | Rate limit por sessão (tenant_id, session_id) para tools os_arquivo. | — | — | Não | — |
| `ferramentas/services/tools_escrita.py` | Tools de escrita da categoria os_arquivo (risco alto, requer aprovação). | — | — | Não | — |
| `ferramentas/services/tools_exclusao.py` | Tools de exclusão da categoria os_arquivo (risco alto, quarentena, soft-delete). | — | — | Não | — |
| `ferramentas/services/tools_leitura.py` | Tools de leitura da categoria os_arquivo (risco baixo, sem aprovação). | — | — | Não | — |
| `ferramentas/services/tools_organizacao.py` | Tools de organização da categoria os_arquivo (risco alto, requer aprovação). | — | — | Não | — |
| `ferramentas/tests/test_resolver_caminho.py` | Testes de resolver_caminho contra RaizAutorizada: caminho válido, traversal, symlink, isolamento. | — | — | Não | — |
| `ferramentas/tests/test_toctou.py` | Testes de detecção de TOCTOU e lock exclusivo por caminho. | — | — | Não | — |
| `interface_no_code/services/ativacao.py` | Cálculo e persistência da trilha de ativação da Empresa (etapas 1–6). | — | — | Não | — |
| `interface_no_code/services/politica_sync.py` | Sincroniza atribuições feitas no painel com o rascunho da Política de IA. | — | — | Não | — |
| `interface_no_code/tests/test_ativacao_trilha.py` | Testes da trilha de ativação (S2/O2). | — | — | Não | — |
| `interface_no_code/tests/test_home_ux.py` | Testes funcionais da Home (S3 - Início, O3). | — | — | Não | — |
| `interface_no_code/tests/test_inbox_ux.py` | Testes funcionais do Inbox de aprovações (S5 - O3). | — | — | Não | — |
| `interface_no_code/tests/test_shell_ux.py` | Testes funcionais do shell da interface (S1 - Shell e prontidão). | — | — | Não | — |
| `mcp_hub/tests/test_e2e_mcp_fluxo.py` | Validacao ponta a ponta: biblioteca global de MCPs, pagina de | — | — | Não | — |
| `mcp_hub/tests/test_melhorias_resiliencia.py` | Testes TDD para as melhorias de resiliência do MCP Hub. | — | — | Não | — |
| `memoria_agentica/__init__.py` | App de memória agêntica de longo prazo (memoria_agentica). | — | — | Não | — |
| `memoria_agentica/admin.py` | Admin do app memoria_agentica. | — | — | Não | — |
| `memoria_agentica/apps.py` | Configuração do app memoria_agentica. | — | — | Não | — |
| `memoria_agentica/benchmarks/__init__.py` | Benchmarks de memória agêntica (CS329Z). | — | — | Não | — |
| `memoria_agentica/camadas/__init__.py` | Camadas de memória CoALA (Working, Episodic, Semantic, Procedural). | — | — | Não | — |
| `memoria_agentica/camadas/episodic.py` | Episodic Memory (Camada 2) — episódios de sessão no cold tier. | — | — | Não | — |
| `memoria_agentica/camadas/procedural.py` | Procedural Memory (Camada 4) — procedimentos/SKILL atoms. | — | — | Não | — |
| `memoria_agentica/camadas/semantic.py` | Semantic Memory (Camada 3) — notas, fatos, regras, correções. | — | — | Não | — |
| `memoria_agentica/camadas/working.py` | Working Memory (Camada 1) — memória volátil de turno. | — | — | Não | — |
| `memoria_agentica/models.py` | Modelos de memória agêntica de longo prazo. | — | — | Não | — |
| `memoria_agentica/services/__init__.py` | Serviços de memória agêntica. | — | — | Não | — |
| `memoria_agentica/services/epoch_adapter.py` | Adaptador EpochDB para memória agêntica. | — | — | Não | — |
| `memoria_agentica/services/escopo.py` | Resolução de escopo de leitura/escrita de memória por tenant/dept/agente/usuario. | — | — | Não | — |
| `memoria_agentica/services/fachada.py` | Fachada MemoriaService — ponto único de acesso à memória agêntica. | — | — | Não | — |
| `memoria_agentica/services/validadores_lcag.py` | Validadores LCAG (Logic-Checking and Guardrails) para dreaming. | — | — | Não | — |
| `memoria_agentica/services/working_memory.py` | Working Memory (Camada 1) — memória volátil de turno. | — | — | Não | — |
| `memoria_agentica/signals.py` | Signals do app memoria_agentica (placeholder para futuros usos). | — | — | Não | — |
| `memoria_agentica/tasks.py` | Celery task de dreaming offline para memória agêntica. | — | — | Não | — |
| `memoria_agentica/tests/__init__.py` | Testes do app memoria_agentica. | — | — | Não | — |
| `memoria_agentica/tests/test_epoch_adapter.py` | Testes unitários de EpochAdapter: remember, search com scope. | — | — | Não | — |
| `memoria_agentica/tests/test_escopo.py` | Testes de constraint de exatamente um escopo em ConfiguracaoMemoria. | — | — | Não | — |
| `memoria_agentica/tests/test_gate_politica_ia.py` | Testes de gate fail-closed: sem política de IA, memória bloqueada. | — | — | Não | — |
| `memoria_agentica/tests/test_isolamento.py` | Testes de isolamento multi-tenant: tenant A não acessa memória do tenant B. | — | — | Não | — |
| `memoria_agentica/urls.py` | URLs do app Memoria Agêntica. | — | — | Não | — |
| `memoria_agentica/views.py` | Views do app Memoria Agêntica. | — | — | Não | — |
| `observabilidade/evals_memoria.py` | Evals de memória agêntica — medição de qualidade antes/depois do dreaming. | — | — | Não | — |
| `observabilidade/views_rag_trilha.py` | Views de auditoria de trilhas RAG (justificativa legal + chunks selecionados). | — | — | Não | — |
| `rag/services/trilha_rag.py` | Registro de trilha de rastreamento de consultas RAG para auditoria. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `ferramentas/tests/test_session_artifacts_seguranca.py` | Avaliação de segurança: registro de artefatos de sessão na sandbox. | — | — | Não | — |
| `interface_no_code/tests/test_session_artifact_download.py` | Avaliação de segurança: download de artefatos de sessão. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `memoria_agentica/services/configuracao_efetiva.py` | Resolução da configuração efetiva de memória agêntica. | — | — | Não | — |
| `memoria_agentica/tests/test_configuracao_efetiva.py` | Testes TDD para enforcement da configuração efetiva de memória. | — | — | Não | — |
| `memoria_agentica/tests/test_injecao_query_trace.py` | Testes TDD para query real e rastreabilidade da injeção de memória. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `memoria_agentica/services/governanca.py` | Serviços de governança, retenção e DSAR da memória agêntica. | — | — | Não | — |
| `memoria_agentica/services/legado_episodico.py` | Compatibilidade de leitura com memória episódica legada. | — | — | Não | — |
| `memoria_agentica/services/sanitizacao.py` | Sanitização e quarentena de conteúdo de memória agêntica. | — | — | Não | — |
| `memoria_agentica/tests/test_governanca_retencao.py` | Testes TDD P2 para governança, retenção e DSAR da memória agêntica. | — | — | Não | — |
| `memoria_agentica/tests/test_legado_compat.py` | Testes TDD para compatibilidade de leitura com memória episódica legada. | — | — | Não | — |
| `memoria_agentica/tests/test_p1_seguranca_qualidade.py` | Testes TDD P1 para segurança e qualidade da memória agêntica. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `memoria_agentica/management/__init__.py` | Pacote memoria_agentica/management — importações e exports | — | — | Não | — |
| `memoria_agentica/management/commands/__init__.py` | Pacote memoria_agentica/management/commands — importações e exports | — | — | Não | — |
| `memoria_agentica/management/commands/migrar_memoria_legada.py` | Comando de migração idempotente da memória episódica legada. | — | — | Não | — |
| `memoria_agentica/services/metricas.py` | Métricas leves de memória agêntica. | — | — | Não | — |
| `memoria_agentica/services/migracao_legado.py` | Migração idempotente da memória episódica legada para MemoriaNota. | — | — | Não | — |
| `memoria_agentica/tests/test_metricas_eval.py` | Testes de métricas e avaliação offline da memória agêntica. | — | — | Não | — |
| `memoria_agentica/tests/test_migracao_legado.py` | Testes TDD para migração idempotente de EpisodicMemory para CoALA. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `memoria_agentica/services/evals.py` | Avaliações offline determinísticas para memória agêntica. | — | — | Não | — |
| `memoria_agentica/tests/test_pendencias_fechamento.py` | Testes TDD para fechamento de pendências P1/P2 de memória agêntica. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `memoria_agentica/tests/test_descontinuacao_legado.py` | Testes TDD para descontinuação controlada da memória legada por tenant. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/tests/test_aviso_turnos_input.py` | Aviso de turnos por input (nao bloqueante) sem trava na sessao aberta. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/tests/test_dashboard_agregacao.py` | Testes da agregação de tokens por dia/provedor do dashboard. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `memoria_agentica/tests/test_injecao_robustez.py` | Robustez da injeção de memória: um metadado ruim não derruba o contexto. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `skills/tests/test_uso_skill_agente.py` | Validação de uso correto de skills pelos agentes. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `a2a_hub/tests/test_tool_a2a.py` | Testes da tool ''a2a_delegar'' (integração A2A -> runtime). | — | — | Não | — |
| `ferramentas/tools_a2a.py` | Tool ''a2a_delegar'' — ponte entre o runtime do agente e o bridge A2A. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/nodes/falha_ferramenta_node.py` | FalhaFerramentaNode: encerra o ciclo quando uma tool falha repetidamente. | — | — | Não | — |
| `agente_runtime/tests/test_falha_tool.py` | Testes da pré-validação de argumentos e da política de erro de ferramenta. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/isolar_conteudo.py` | Isolamento de conteúdo não confiável injetado no prompt do LLM. | — | — | Não | — |
| `agente_runtime/grafo/tests/test_envelope_integracao.py` | Testes de integração: system prompt real contém a instrução de delimitador, | — | — | Não | — |
| `agente_runtime/grafo/tests/test_isolar_conteudo.py` | Testes de regressão para 'agente_runtime.grafo.isolar_conteudo'. | — | — | Não | — |
| `agente_runtime/grafo/tests/test_seguranca_input.py` | Testes de regressão para 'seguranca_input.py' com detecção em dois níveis. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `permissoes/execucao.py` | Validação unificada de execução de comandos na sandbox. | — | — | Não | — |
| `permissoes/tests/test_execucao_segura.py` | Testes de regressão para 'permissoes.executar.validar_execucao' e | — | — | Não | — |
| `tests/test_pl2338_nao_e_lei.py` | Teste anti-regressão: garante que o PL 2338/2023 não seja afirmado como "Lei 15.160/2025". | — | — | Não | — |

## Cobertura Completa (sync automático)

| `scripts/verifica_pl2338.py` | Verifica que nenhum arquivo do repo afirma que PL 2338/2023 é Lei 15.160/2025. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/tests/test_isolamento_tenant_runtime.py` | Testes de isolamento multi-tenant no runtime do agente. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `billing_byok/tests/test_criptografia_pbkdf2.py` | Testes de unidade para derivacao PBKDF2 da chave Fernet. | — | — | Não | — |
| `harness_base_pme/tests/test_settings_cache.py` | Testes de unidade para configuracao CACHES nos guardrails (issue #10). | — | — | Não | — |
| `interface_no_code/tests/test_chat_isolamento_tenant.py` | Testes de isolamento cross-tenant em todas as entradas de chat (issue #12). | — | — | Não | — |
| `multi_tenant/tests/__init__.py` | Pacote multi_tenant/tests — importações e exports | — | — | Não | — |
| `multi_tenant/tests/test_plan_status.py` | Testes de unidade para maquina de estados Tenant.plan_status. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `multi_tenant/tests/test_isolamento_multitenant.py` | Testes de isolamento multi-tenant do Harness Base PME. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `scripts/pytest_ratchet.py` | Ratchet de testes: falhas legadas podem diminuir, nunca aumentar. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `interface_no_code/tests/test_dashboard_home.py` | Regressão do dashboard (issue #23): 200 com e sem provedores configurados. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `permissoes/tests/test_throttle_ip.py` | Testes do IP usado na chave do throttle (issue #17: bypass via XFF). | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/output_filter.py` | Output filter de defesa em profundidade para injeção indireta via RAG. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `agente_runtime/grafo/tests/test_output_filter.py` | Testes do output filter de defesa em profundidade (issue #24). | — | — | Não | — |
| `agente_runtime/grafo/tests/test_sandbox_politica.py` | Testes do isolamento obrigatório da Política de IA (issue #9). | — | — | Não | — |
| `harness_base_pme/tests/test_setup_leigo_sem_segredo.py` | O setup do piloto nunca imprime segredo — nem prefixo. | — | — | Não | — |
| `agente_runtime/tests/test_mcp_politica_ia.py` | TDD: a Política de IA é o mapa de autorização dos MCPs. | — | — | Não | — |
| `ferramentas/tests/test_bridge_mcp_politica.py` | TDD: o bridge MCP respeita a Política de IA como mapa de autorização. | — | — | Não | — |
| `harness_base_pme/tests/test_jekyll_pages.py` | Garante que o GitHub Pages (Jekyll) não quebra por tag Liquid no Markdown. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `mcp_hub/services/oauth_nativo.py` | OAuth 2.1 nativo MCP (DCR/PKCE). | — | — | Não | — |
| `mcp_hub/tests/test_oauth_nativo.py` | Testes OAuth 2.1 nativo MCP. | — | — | Não | — |
| `mcp_hub/views_oauth.py` | Views OAuth 2.1 do MCP Hub. | — | — | Não | — |

## Cobertura Completa (sync automático)

| `auditoria/services/__init__.py` | Services do app de auditoria. | — | — | Não | — |
| `auditoria/services/financeiro.py` | Trilha auditavel de movimentacao de dinheiro feita por agentes. | — | — | Não | — |
| `auditoria/tests/test_financeiro.py` | Testes da trilha financeira auditavel e da aprovacao humana obrigatoria. | — | — | Não | — |
