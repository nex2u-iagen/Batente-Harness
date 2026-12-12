# Adendo de sincronização — 006-a2a-hub

> Feature: `006-a2a-hub`
> Identificador: `006`
> Data: `2026-11-14`
> Cenário: `legado`

## Vigência

Vigente desde 2026-11-14.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Entrega o hub Agent-to-Agent (A2A): app `a2a_hub/` para protocolo Agent-to-Agent com marketplace e runtime de conexões agent↔agent, plug-and-play, audit log, telemetry, observabilidade e segurança. Usa a2a-sdk oficial (v1.1.2) para discovery, delegação e monitoramento de tarefas entre agentes. Segue padrões provados do MCP Hub (models, views, bridge, Vault, audit). Entrega MVP com JSON-RPC 2.0, Agent Cards locais/externas, autenticação via Vault e structured logging.

Ações concluídas: **30 de 30** (todas as ações de `actions.md` marcadas `[X]`).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/architecture.md` | Componentes / A2A | componente-novo | App `a2a_hub/` com Agent Cards, delegação de tarefas, bridge e audit log; ler `#a2a-hub` |
| `_reversa_sdd/domain.md` | Regras de negócio | regra-nova | RN de A2A: delegação via JSON-RPC 2.0 com lifecycle de Task, Agent Cards para discovery, audit log de delegações, conexões escopadas por tenant, credenciais no Vault |
| `legacy-impact.md` (feature) | Tabela de arquivos afetados | delta-de-dados | 13 arquivos mapeados, incluindo models, serviços, views, forms, URLs, templates, admin e testes |
| `legacy-impact.md` (feature) | Diff conceitual | componente-novo | Protocolo A2A é novo, não substitui componente existente; apenas `INSTALLED_APPS`, URLs raiz e sidebar modificados |

## Regras sob vigilância

- W001, W002, W003, W004, W005 — ver `_reversa_forward/006-a2a-hub/regression-watch.md`

## Fontes

- `_reversa_forward/006-a2a-hub/actions.md`
- `_reversa_forward/006-a2a-hub/requirements.md`
- `_reversa_forward/006-a2a-hub/legacy-impact.md`
- `_reversa_forward/006-a2a-hub/regression-watch.md`
