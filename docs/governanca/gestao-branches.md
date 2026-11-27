# Gestão de Branches e Fluxo de Projeto

> Status: ativo para o piloto. Define como organizar `main`, `dev` e branches de trabalho sem quebrar o fluxo de release.

## Objetivo

- Manter `main` sempre estável e pronta para piloto/release.
- Dar espaço para desenvolvimento completo em `dev`.
- Isolar trabalho em branches pequenas, revisáveis e com CI verde.

## Níveis de branch

| Nível | Padrão | Base | PR destino | Quando usar | Regra |
|---|---|---|---|---|---|
| Estável | `main` | — | — | Release/piloto/produção | Protegida. Sem push direto. Só merge por PR com gates verdes e revisão. |
| Integração | `dev` | `main` | `main` | Integração de features/fixes concluídos | Base padrão do desenvolvimento. Deve passar CI. |
| Feature | `feat/<escopo>` | `dev` | `dev` | Nova capacidade ou evolução | Escopo pequeno, um objetivo, testes do escopo. |
| Correção | `fix/<escopo>` | `dev` | `dev` | Bug não urgente | Incluir reprodução/teste quando possível. |
| Hotfix | `hotfix/<escopo>` | `main` | `main` e `dev` | Incidente de produção/piloto ou segurança | Corrigir mínimo necessário; depois backport para `dev`. |
| Release (opcional) | `release/<versao>` | `dev` | `main` e `dev` | Congelar para smoke, docs e tag | Usar quando houver janela de estabilização. |
| Docs/Chore | `docs/<escopo>`, `chore/<escopo>` | `dev` ou `main` | mesma base | Documentação ou manutenção | Se afetar piloto público, pode ir direto para `main` por PR pequeno. |

## Fluxo padrão

```text
feat/*   fix/*   docs/*
   \       |       /
    \      |      /
         dev  -----------------------> PR release -----------------> main
          ^                                                           |
          |------------------------- backport/hotfix -----------------|
```

## Regras de proteção (GitHub)

### `main`
- Exigir Pull Request antes de merge.
- Exigir status checks verdes: `lint`, `deploy`, `test` (ajustar nomes aos jobs reais do CI).
- Exigir pelo menos 1 aprovação.
- Bloquear push direto e force-push.
- Exigir branch atualizada antes do merge (opcional, recomendado).

### `dev`
- Exigir Pull Request antes de merge.
- Exigir CI verde.
- Force-push desabilitado (exceto mantenedores, se necessário).

## Definição de pronto

### PR para `dev`
- [ ] Escopo focado e explicado.
- [ ] `ruff check .` e `ruff format --check .` OK.
- [ ] `pytest` do escopo OK.
- [ ] `makemigrations --check` OK quando houver mudança de modelo.
- [ ] Sem segredos, sem dados pessoais em logs/prints.

### PR para `main` (release/piloto)
- [ ] Tudo do PR para `dev`.
- [ ] `docker compose config` OK quando houver mudança de deploy/compose.
- [ ] `./scripts/smoke_release.sh` OK em ambiente Docker limpo.
- [ ] `CHANGELOG.md` e versão atualizados.
- [ ] Docs de operação/setup atualizadas se o fluxo mudou.
- [ ] Backup/restore drill validado antes de piloto público aberto.

## Situação atual e migração recomendada

Estado observado: branch `feat/aviso-turnos-por-input-sem-trava` muito à frente de `origin/main`, com temas mistos e working tree sujo. Não abrir PR gigante direto para `main`.

### Passos seguros

1. **Backup:** `git branch backup/feat-aviso-turnos-2026-11-27`
2. **Curar working tree:** separar mudanças por tema; não commitar WIP misto.
3. **PR pequeno para `main`:** criar `docs/piloto-readiness` a partir de `origin/main` com apenas docs/setup/segurança/templates.
4. **Criar/usar `dev`:** integrar runtime/features por PRs temáticos (`fix/chat-*`, `fix/sandbox-*`, `feat/memoria-*`).
5. **Promover:** PR `dev -> main` somente após gates + smoke + checklist de release.

## Convenções de nomenclatura

- Branch: `feat/chat-etapa-dinamica`, `fix/relatorio-passos-fallback`, `hotfix/0.2.16-auth`.
- Commit: `feat: ...`, `fix: ...`, `docs: ...`, `chore: ...`, `refactor: ...`, `test: ...`.
- Tag: `vX.Y.Z` na `main`, após merge de release.

## O que não fazer

- Não fazer push direto em `main`.
- Não misturar docs de piloto com refatorações grandes no mesmo PR.
- Não commitar `.env`, `.vault/`, `data/`, dumps, chaves ou logs.
- Não usar `--force` em branches compartilhadas sem alinhamento.