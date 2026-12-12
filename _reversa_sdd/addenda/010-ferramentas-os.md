# Adendo — ferramentas_os (010-ferramentas-os)

> Identificador: `010-ferramentas-os`
> Data: `2026-11-17`
> Cenário: legado

## Vigência

Vigente desde 2026-11-17.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Entrega da categoria `os_arquivo` com 16 tools unitárias de manipulação de arquivos do sistema operacional, ancorada no SDD blindado de `_reversa_sdd/ferramentas_os/`. Segue o princípio D003 ("Código impõe, Prompt sugere"): o LLM propõe a operação, mas a segurança (sandbox, allowlist, gate humano, quarentena, rate limit, anti-TOCTOU) vive no código. Fluxo sandbox-first/apply-after: simulação → auditoria → aprovação humana → aplicação atômica com lock e anti-TOCTOU. Nenhuma tool executa código/shell. 23 ações de `actions.md` concluídas (100%).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/architecture.md` | C4 Componentes — agente_runtime | componente-extendido | App `ferramentas` expande seu núcleo com a categoria `os_arquivo` (16 tools), mantendo o papel de núcleo compartilhado de tools |
| `_reversa_sdd/domain.md` | ToolBus e Allowlist | regra-nova | RN-02 a RN-08: regras de escrita, exclusão com quarentena, rate limit, anti-TOCTOU, backup automático e fail-closed de política de IA para `os_arquivo` |
| `_reversa_sdd/domain.md` | Multi-Tenancy Rigoroso | componente-novo | `RaizAutorizada` por tenant/department com isolamento físico e lógico obrigatório |
| `_reversa_sdd/domain.md` | Princípios de Design | componente-novo | D003 aplicado à categoria `os_arquivo`: sandbox, allowlist, gates e aprovação em código |
| `_reversa_sdd/inventory.md` | Módulos (apps Django) | componente-novo | `ferramentas/` expande com 4 modelos novos, 7 serviços, 5 templates, 7 testes e 1 migration |
| `_reversa_sdd/ferramentas_os/requirements.md` | Visão Geral | componente-novo | 16 tools unitárias implementadas (5 leitura, 6 escrita, 3 exclusão, 2 organização) |
| `_reversa_sdd/ferramentas_os/design.md` | resolver_caminho | componente-extendido | `resolver_caminho` blindado contra `RaizAutorizada` com `.resolve()`, `is_relative_to`, modo de operação e tamanho máximo |
| `_reversa_sdd/ferramentas_os/design.md` | Fluxo Sandbox-First | componente-novo | Fluxo apply-after completo: simulação → auditoria → aprovação → aplicação com lock exclusivo e anti-TOCTOU |

## Regras sob vigilância

| ID | Apontador |
|----|-----------|
| W-001 | `_reversa_forward/010-ferramentas-os/regression-watch.md` |
| W-002 | `_reversa_forward/010-ferramentas-os/regression-watch.md` |
| W-003 | `_reversa_forward/010-ferramentas-os/regression-watch.md` |
| W-004 | `_reversa_forward/010-ferramentas-os/regression-watch.md` |
| W-005 | `_reversa_forward/010-ferramentas-os/regression-watch.md` |
| W-006 | `_reversa_forward/010-ferramentas-os/regression-watch.md` |

## Fontes

- `_reversa_forward/010-ferramentas-os/requirements.md`
- `_reversa_forward/010-ferramentas-os/roadmap.md`
- `_reversa_forward/010-ferramentas-os/actions.md`
- `_reversa_forward/010-ferramentas-os/legacy-impact.md`
- `_reversa_forward/010-ferramentas-os/regression-watch.md`
- `_reversa_sdd/ferramentas_os/requirements.md`
- `_reversa_sdd/ferramentas_os/design.md`
- `_reversa_sdd/architecture.md`
- `_reversa_sdd/domain.md`
