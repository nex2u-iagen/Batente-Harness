# Adendo de sincronização — 003-motor-de-agentes

> Feature: `003-motor-de-agentes`
> Identificador: `003`
> Data: `2026-11-16`
> Cenário: `legado`

## Vigência

Vigente desde 2026-11-16.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Entrega o motor de agentes: fundação determinística, auditável e observável. Inclui modelo `AgentSpec`, checkpointer Postgres do LangGraph, modelo de configuração de modelos por tenant, serviço de modelos (BYOK + plataforma), migração de aprovação para `interrupt()`/`Command(resume)`, event store de traces, medição de custo, blueprints de grafo (react_loop, vision_loop, spec_loop, geracao_loop), ToolBus LangChain, bridge MCP, gate de aprovação, app de análise DuckDB (analise), app de observabilidade OTel, servidor/cliente A2A, skill criador-de-skills, página de configurações, organograma PME, auditoria por agente, modos de execução, automação com Celery beat, provedores LLM, governance level, presets MCP, tools REST, wizard de agente, skills invisíveis, página de configurações consolidada.

Ações concluídas: **91 de 91** (todas as ações de `actions.md` marcadas `[X]`).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/architecture.md` | Componentes / Agente Runtime | componente-novo | Motor de agentes com grafo compilado, blueprints, checkpointer, event store; ler `#agente-runtime` |
| `_reversa_sdd/domain.md` | Regras de negócio | regra-nova | RN do motor de agentes: aprovação via interrupt/Command, isolamento por tenant, mediação de custo, gate de aprovação, observabilidade por sessão |

## Regras sob vigilância

- W001–W012 — ver `_reversa_forward/003-motor-de-agentes/regression-watch.md`

## Fontes

- `_reversa_forward/003-motor-de-agentes/actions.md`
- `_reversa_forward/003-motor-de-agentes/legacy-impact.md`
- `_reversa_forward/003-motor-de-agentes/regression-watch.md`

## Atualização 2026-11-16

Delta novo da reexecução após conclusão completa da feature 003:

- Todas as 91 ações da feature estão concluídas (FASES 0–6 fechadas).
- Código implementado: blueprints (react_loop, vision_loop, spec_loop, geracao_loop), registry de blueprints, ToolBus LangChain, bridge MCP com `testar_conexao`, nós de gate/verificação, observabilidade (traco, guardrails, avaliacao, paineis), app A2A, app analise (DuckDB), agente_runtime/vida.py, skills (analista-dados, criador-de-skills), dsh_adapter, views_mcp (mcp_testar), bridge_mcp.testar_conexao.
- `legacy-impact.md` gerado: 35 arquivos afetados mapeados com tipos de impacto.
- `regression-watch.md` gerado: 12 watch items (W001–W012).
- Gates locais verdes: `ruff check` (All checks passed), `lint_ratchet` (660 = 660, baseline atualizado), `validate_traceability --sync --inject` (597/597 válido), `makemigrations --check` (sem mudanças).
- Política de edição do legado: `allowLegacyEdits: true`, `allowedPaths: []` (projeto inteiro liberado para esta execução).
