# Adendo de sincronização — 005-mcp-hub-leigo

> Feature: `005-mcp-hub-leigo`
> Identificador: `005`
> Data: `2026-11-14`
> Cenário: `legado`

## Vigência

Vigente desde 2026-11-14.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Entrega o `McpActivationLog` (model com campos: employee FK, preset FK, connector_id UUID, metodo choices, message_text, created_at) com migração e índices, para registro de ativações de presets MCP no modo leigo.

Ações concluídas: **15 de 15** (todas as ações de `actions.md` marcadas `[X]`).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/domain.md` | Regras de negócio | regra-nova | Registro de ativações de presets MCP com employee, preset, conector, método e mensagem |

## Regras sob vigilância

- W001, W002 — ver `_reversa_forward/005-mcp-hub-leigo/regression-watch.md`

## Fontes

- `_reversa_forward/005-mcp-hub-leigo/actions.md`
- `_reversa_forward/005-mcp-hub-leigo/legacy-impact.md`
- `_reversa_forward/005-mcp-hub-leigo/regression-watch.md`
