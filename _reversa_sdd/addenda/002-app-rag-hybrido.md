# Adendo de sincronização — 002-app-rag-hybrido

> Feature: `002-app-rag-hybrido`
> Identificador: `002`
> Data: `2026-11-14`
> Cenário: `legado`

## Vigência

Vigente desde 2026-11-14.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Entrega o motor Graph Híbrido independente do app `rag`: modelos `RagDocumento`, `RagChunk`, `RagQueryLog`; leitura multi-formato (PDF/CSV/XLSX/texto), chunking, embeddings CPU com fastembed/ONNX, base vetorial ChromaDB com isolamento por tenant/department, amostragem semântica, schema ontológico, extração de entidades/relações, agregação map-reduce, Cypher determinístico para Neo4j, recuperação vetorial top-k, consulta ao grafo, geração aumentada (vetor + grafo → prompt pt-br), serviço público `recuperar_contexto()`, auditoria via `RagQueryLog` e admin Django. Posteriormente, a feature 009 substituiu ChromaDB+Neo4j por EpochDB como único armazenamento do RAG.

Ações concluídas: **26 de 26** (todas as ações de `actions.md` marcadas `[X]`).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/architecture.md` | Componentes de RAG | componente-novo | App `rag` com modelos, leitura, chunking, embeddings, recuperação e geração aumentada; ler `#app-rag` |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-nova | RN do app RAG: recuperação isolada por department/tenant, geração aumentada com fallback gracioso, auditoria de consultas |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-removida | Regras de ChromaDB e Neo4j como backends próprios do app RAG (substituídos pela feature 009) |
| `legacy-impact.md` (feature) | Tabela de arquivos afetados | delta-de-dados | 20 arquivos mapeados, incluindo models, migrations, serviços, views e admin do app `rag` |
| `legacy-impact.md` (feature) | Diff conceitual | delta-de-contrato-externo | ChromaDB+Neo4j do app RAG foram substituídos por EpochDB (feature 009); control plane preservado |

## Regras sob vigilância

- W001, W002, W003, W004, W005, W006 — ver `_reversa_forward/002-app-rag-hybrido/regression-watch.md`

## Fontes

- `_reversa_forward/002-app-rag-hybrido/actions.md`
- `_reversa_forward/002-app-rag-hybrido/legacy-impact.md`
- `_reversa_forward/002-app-rag-hybrido/regression-watch.md`
