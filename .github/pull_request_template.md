## Resumo

O que mudou e por quê, em no máximo 3 linhas.

## Issue

Closes #

<!-- Use `Closes #N` só quando o critério de aceite da issue for integralmente atendido.
     Caso contrário, use `Refs #N`. -->

## Causa raiz

<!-- O defeito em si, não o sintoma. Ex.: "o delete filtrava por escopo e apagava a
     camada inteira" e não "a reindexação apagava documentos". -->

## Prova vermelho → verde

Antes (sem a correção):

```text
$ <comando do teste>  →  FAILED
```

Depois (com a correção):

```text
$ <comando do teste>  →  PASSED
```

## Tipo de mudança

- [ ] Bug fix — severidade: sev:1 / sev:2 / sev:3
- [ ] Feature
- [ ] Refactor
- [ ] Docs / chore
- [ ] Segurança / compliance

## Escopo declarado

Arquivos que este PR deve tocar (diff fora da lista faz o PR voltar):

- `caminho/arquivo.py`
- `caminho/teste.py`

## Checklist

- [ ] Issue de origem com reprodução e critério de aceite verificável
- [ ] Um único assunto (sem refactor de carona)
- [ ] Sem segredos, tokens ou dados pessoais no diff e nos logs
- [ ] `ruff check .` OK
- [ ] `ruff format --check` OK (escopo)
- [ ] `python scripts/lint_ratchet.py` OK (dívida não subiu)
- [ ] `python scripts/validate_traceability.py` OK
- [ ] `makemigrations --check --dry-run` OK, se aplicável
- [ ] `uv lock --check` OK, se dependências mudaram
- [ ] `pytest` do escopo **e do módulo vizinho** OK
- [ ] Diff limitado aos arquivos declarados acima
- [ ] Docs/README atualizados, se o comportamento ou o fluxo mudou
- [ ] CLA assinado (obrigatório para contribuição externa)

## Risco e rollback

Risco: <!-- o que pode quebrar e para quem -->

Rollback: <!-- revert do squash merge / flag / migration reversa -->

## Evidência

Cole comandos e saídas relevantes (sem segredos).
