# Adendo — memoria_agentica (011-memoria-agentica)

> Identificador: `011-memoria-agentica`
> Data: `2026-11-17`
> Cenário: legado

## Vigência

Vigente desde 2026-11-17.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Entrega da memória agêntica de longo prazo: app `memoria_agentica/` com 4 camadas CoALA (Working, Episodic, Semantic, Procedural) persistidas em EpochDB 1.11.2 (banco único do RAG, feature 009), com aprendizado via dreaming offline (Celery beat diário). Gate fail-closed de política de IA: sem política ativa, memória é desabilitada. 48 de 48 ações do `actions.md` concluídas (100%).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/architecture.md` | C4 Componentes — agente_runtime | componente-extendido | `memoria_agentica/` adicionado como app autônomo de memória, não altera `agente_runtime` |
| `_reversa_sdd/domain.md` | Multi-Tenancy Rigoroso | componente-novo | `ConfiguracaoMemoria` com isolamento por tenant (exatamente um escopo) |
| `_reversa_sdd/domain.md` | LGPD + PL 2338 Compliance | componente-novo | Modelos suportam anonimização, retenção e expiração de memórias |
| `_reversa_sdd/domain.md` | Princípios de Design | componente-novo | D005 respeitado: `memoria_agentica` não importa `memoria/` nem `rag/` diretamente |
| `_reversa_sdd/inventory.md` | Módulos (apps Django) | componente-novo | `memoria_agentica/` adicionado como 20º app Django |
| `_reversa_sdd/memoria_agentica/requirements.md` | Visão Geral | componente-novo | 4 camadas CoALA, EpochDB storage único, dreaming offline |
| `_reversa_sdd/memoria_agentica/design.md` | Interface — EpochAdapter | componente-novo | Mapeamento contra API real do EpochDB 1.11.2 validado (T-08.1 concluída) |
| `_reversa_sdd/memoria_agentica/design.md` | Fluxo 1 | componente-novo | Gate fail-closed de política de IA (passo 0) implementado |
| `interface_no_code/templates/interface_no_code/politica_ia/canvas.html` | Política de IA | componente-extendido | Seção 9 (Memória e aprendizado) adicionada ao canvas da política de IA |

## Regras sob vigilância

| ID | Apontador |
|----|-----------|
| W-001 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-002 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-003 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-004 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-005 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-006 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-007 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-008 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |
| W-009 | `_reversa_forward/011-memoria-agentica/regression-watch.md` |

## Fontes

- `_reversa_forward/011-memoria-agentica/requirements.md`
- `_reversa_forward/011-memoria-agentica/roadmap.md`
- `_reversa_forward/011-memoria-agentica/actions.md`
- `_reversa_forward/011-memoria-agentica/legacy-impact.md`
- `_reversa_forward/011-memoria-agentica/regression-watch.md`
- `_reversa_sdd/memoria_agentica/requirements.md`
- `_reversa_sdd/memoria_agentica/design.md`
- `_reversa_sdd/architecture.md`
- `_reversa_sdd/domain.md`
