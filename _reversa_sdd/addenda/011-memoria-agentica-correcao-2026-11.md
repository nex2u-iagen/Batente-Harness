# Adendo de correção — 011-memoria-agentica (supersessão e namespace)

> Feature: `011-memoria-agentica`
> Identificador: `011-correcao`
> Data: `2026-11-29`
> Cenário: `legado`
> Origem: `BUG-20261129-6YCR`, `BUG-20261129-FK5T`

## Vigência

Vigente desde 2026-11-29. Corrige a redação de `_reversa_sdd/memoria_agentica/design.md`

Superado pela re-extração de 2026-12-11.
sem alterar o arquivo original.

## Correção 1 — direção de `superseded_by`

O design original descrevia a supersessão como "criar novo com `remember()` e
`superseded_by` nos metadados". A redação induzia a gravar `superseded_by` no
registro **novo**, o que inverte o sentido do campo (o modelo Django
`MemoriaNota.superseded_by` é uma FK para "quem me substituiu").

Regra vigente:

| Registro | Metadado | Sentido |
|----------|----------|---------|
| novo | `supersedes = old_id` | este registro substitui o antigo |
| antigo | `_deleted = true` + `superseded_by = new_id` | este registro foi substituído pelo novo |

Implementação: `memoria_agentica/services/epoch_adapter.py::supersede`.
Teste: `memoria_agentica/tests/test_epoch_adapter.py::TestEpochAdapter::test_supersede_cria_novo_e_marca_antigo`.

## Correção 2 — namespace inclui departamento

O design descrevia o namespace como `{nivel}:{agente_id}:{usuario_id}`. No
escopo de departamento, `agente_id` é vazio e todos os departamentos de um
tenant colidiam em `department::`.

Regra vigente: o slot central do namespace é `agente_id or department_id`.

Implementação: `memoria_agentica/services/fachada.py::namespace_do_escopo`.
Teste: `memoria_agentica/tests/test_isolamento.py::TestNamespaceEscopo`.

## Impacto

Nenhuma regra de negócio muda: o isolamento por departamento já era requisito
(RF-03) e a supersessão já previa o vínculo antigo→novo. O adendo apenas alinha
a descrição técnica ao comportamento correto.
