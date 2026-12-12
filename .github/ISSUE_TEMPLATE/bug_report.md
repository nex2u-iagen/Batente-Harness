---
name: Bug report
about: Relate um problema reproduzível
title: "[bug] "
labels: ["bug"]
assignees: []
---

## Severidade

<!-- Marque uma. Ver docs/processo-correcoes.md -->

- [ ] **sev:1** — cross-tenant, path traversal, perda de dado, execução indevida (≤ 48h)
- [ ] **sev:2** — bug funcional sem perda de dado (próximo ciclo)
- [ ] **sev:3** — cosmético, dívida, docs (backlog)

## Área

<!-- area:runtime, area:rag, area:chat, area:ferramentas, area:permissoes,
     area:observabilidade, area:deploy, area:ui -->

## Descrição

O problema em uma frase, e o que ele impede.

## Passos para reproduzir

1.
2.
3.

<!-- Reprodução mínima: o menor caminho que ainda mostra o defeito. -->

## Comportamento esperado

O que deveria acontecer.

## Comportamento atual

O que aconteceu de fato. Inclua logs/prints sem segredos.

## Critério de aceite

<!-- Verificável por teste. Ex.: "com RAG_HABILITADO=1 e dois documentos indexados,
     reindexar um deles mantém o outro consultável" — e não "corrigir a reindexação". -->

1.

## Ambiente

- Versão/commit:
- Modo: dev / full / prod
- SO:
- Docker/Compose:
- Navegador (se UI):

## Evidência

```text
<comando, saída do erro, trecho de log>
```

## Dados sensíveis

- [ ] Removi segredos, tokens, dados pessoais e conteúdo confidencial dos logs/prints.
