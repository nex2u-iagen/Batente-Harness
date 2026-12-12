# Adendo de sincronização — 009-epochdb-banco-unico-rag

> Feature: `009-epochdb-banco-unico-rag`
> Identificador: `009`
> Data: `2026-11-14`
> Cenário: `legado`

## Vigência

Vigente desde 2026-11-14.

Superado pela re-extração de 2026-12-11.

## Resumo da entrega

Substitui os três armazenamentos atuais do motor de RAG — ChromaDB, pgvector e Neo4j — por um único **EpochDB** operado como servidor HTTP para vetores e grafo. O app continua controlando autorização, geração de embeddings e extração/validação de triplas. O modelo local é o padrão; Gemini é opcional somente quando a política corporativa autorizar processamento externo. A recuperação é isolada por tenant, agente e sessão, com acesso a conhecimento de departamento/empresa explicitamente habilitado por agente. A feature mantém auditoria, governança, observabilidade e os gates de conformidade do Harness.

Ações concluídas: **45 de 48** (FASES 0–6 entregues; FASE 7 gates finais fechados em 2026-11-14: ruff check, ruff format, lint_ratchet baseline, makemigrations --check, django check, validate_traceability 571/571; zero chromadb/neo4j/pgvector em código de produção; checklist P0–P3 marcado; `requirements.md` status Concluído).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|----------|-------|-----------------|-------|
| `_reversa_sdd/architecture.md` | Componentes de RAG / Armazenamento | componente-novo | O serviço `epochdb` (mesma imagem do app) passa a ser o único backend de vetor+grafo, substituindo chroma+pgvector+neo4j; ler `#componentes-rag` e `#servico-epochdb` |
| `_reversa_sdd/architecture.md` | Rede / Containers | delta-de-contrato-externo | `epochdb` fica só na rede `backend` (`internal: true`), sem porta publicada; app/celery/beat mantêm egress na `frontend` |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-alterada | RN-01: EpochDB é o único armazenamento do RAG (vetor+grafo+metadados); chroma/pgvector/neo4j removidos integralmente |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-alterada | RN-02: embeddings gerados pelo app via B2 (`POST /internal/embed`); modelo local padrão, Gemini só com política corporativa; chave nunca sai do vault/app |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-nova | RN-04: EpochDB como servidor HTTP num único processo (escritor único); app e Celery conectam como clientes remotos |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-nova | RN-06: isolamento em camadas — instância física por tenant (`storage_dir/tenants/<id>`), filtro lógico `tenant_id` obrigatório, rede interna sem porta, `X-Tenant` validado por allowlist |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-nova | RN-07: corte limpo — sem migrador de dados chroma/pgvector/neo4j → EpochDB; retorno via reindexação de `RagDocumento` PENDING |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-nova | RN-08: memória privada por tenant+agente+sessão; fontes departamento/empresa opt-in por agente; empresa desabilitada por padrão |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-nova | RN-10: extração de entidades/relações passo explícito do app, separado dos embeddings; triplas validadas com proveniência/confiança/versão |
| `_reversa_sdd/domain.md` | Regras de negócio do RAG | regra-removida | Remoção de regras associadas a neo4j_habilitado/uri/username/password e tabela `rag_embeddings` (coluna vector pgvector) |
| `data-delta.md` (feature) | 1.1 Campos removidos | delta-de-dados | `rag_tenantragconfig`: removidos `neo4j_habilitado`, `neo4j_uri`, `neo4j_username`, `neo4j_password` (migration M2, Fase 3) |
| `data-delta.md` (feature) | 1.2 Tabelas removidas | delta-de-dados | `rag_embeddings` (coluna `vector` do pgvector) removida; vetores vivem só no EpochDB (migration M3, Fase 5) |
| `data-delta.md` (feature) | 1.3 Campos alterados | delta-de-dados | `rag_ragchunk`: `chroma_id` (unique) renomeado para `vetor_id` (unique) — ID externo passa a ser o `memory_id` do EpochDB (migration M1, Fase 4) |
| `data-delta.md` (feature) | 1.5 Settings | delta-de-contrato-externo | Removidos: `RAG_BACKEND_VETORIAL`, `CHROMA_DB_PATH`, `NEO4J_*`. Novos: `EPOCHDB_URL`, `EPOCHDB_STORAGE_DIR`, `EPOCHDB_TIMEOUT`, `EPOCHDB_TOKEN`, `RAG_EMBED_URL`, `RAG_EMBED_TOKEN`. `RAG_BACKEND` transitória removida na Fase 5 |
| `data-delta.md` (feature) | 3. Migrações Django | delta-de-dados | M1 `0008_rename_chroma_id_vetor_id`, M2 `0009_remove_tenantragconfig_neo4j_*`, M3 `0010_drop_rag_embeddings` — ordem M2 → M1 → M3, cada uma com `makemigrations --check` + `migrate` verdes |
| `data-delta.md` (feature) | 2. Data plane | componente-novo | EpochDB armazena vetores, chunks indexados, KG de triplas e memória recuperável por tenant em `storage_dir/tenants/<id>/`; metadados obrigatórios incluem `tenant_id`, tipo de escopo, IDs de origem |

## Regras sob vigilância

Não há `regression-watch.md` nesta feature. Não há IDs de watch items (W001, ...) registrados.

## Fontes

- `_reversa_forward/009-epochdb-banco-unico-rag/requirements.md`
- `_reversa_forward/009-epochdb-banco-unico-rag/data-delta.md`
- `_reversa_forward/009-epochdb-banco-unico-rag/actions.md`
- `_reversa_forward/009-epochdb-banco-unico-rag/progress.jsonl`
- `_reversa_forward/009-epochdb-banco-unico-rag/investigation.md`
- `_reversa_forward/009-epochdb-banco-unico-rag/melhorias.md`
- `_reversa_sdd/architecture.md`
- `_reversa_sdd/domain.md`

## Atualização 2026-11-14

Delta novo da reexecução após conclusão completa da feature:

- Todas as 48 ações da feature estão concluídas (FASES 0–7 fechadas). Ações da FASE 7 (T070, T071, T072) marcadas `[X]` em `actions.md`.
- `legacy-impact.md` gerado: 16 arquivos afetados mapeados com severidades HIGH/MEDIUM/BAIXO; regras preservadas RN-03/RN-05; regras modificadas RN-01/RN-02; regras neo4j_* e `rag_embeddings` removidas.
- `regression-watch.md` gerado: 12 watch items (W001–W012) + 4 observações sem peso de regressão (L-03, L-04, L-05, L-06).
- `requirements.md` status **Concluído**; `melhorias.md` checklist P0–P3 marcado `[x]`; `progress.jsonl` atualizado.
- Gates locais verdes: `ruff check` (All checks passed), `ruff format` (limpo), `lint_ratchet` (657 = 657, dívida não cresceu), `makemigrations --check` (sem mudanças), `django check` (0 issues), `validate_traceability` (571/571 válido).
- Zero `chromadb`/`neo4j`/`pgvector` em código de produção (apenas comentários e migrações históricas).
- Política de edição do legado: `allowLegacyEdits: true`, `allowedPaths: []` (projeto inteiro liberado para esta execução).
