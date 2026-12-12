# Processo de Correções

> Status: ativo · Aplica-se a toda correção que entra em `main`, nossa ou da comunidade.
> Complementa `docs/standards/python.md`, `docs/standards/cicd.md` e `docs/governanca/gestao-branches.md`.

## Objetivo

Garantir que toda correção entregue em `main` seja **reproduzível, verificável e reversível**.
A regra central é simples: **nenhuma correção entra sem prova de falha**.

O processo existe porque o modo mais comum de correção frágil é consertar o sintoma
reportado sem provar que o defeito existia e sem garantir que ele não volta.

## Princípios

| # | Princípio | Consequência prática |
|---|---|---|
| 1 | Issue é a fonte da verdade | Sem issue com reprodução e critério de aceite, não há PR. |
| 2 | Vermelho antes de verde | O teste falha na `main` antes da correção e passa depois. |
| 3 | Um PR, uma issue, um assunto | Correção de carona (refactor, rename, formatação) vira outro PR. |
| 4 | Quem mantém valida | Teste de terceiro é insumo; a aprovação depende de reproduzirmos. |
| 5 | Escopo declarado | Diff fora dos arquivos anunciados no PR faz o PR voltar. |
| 6 | Reversível por padrão | Todo PR declara risco e caminho de rollback. |

## Fluxo em 6 portões

```text
issue ──▶ vermelho ──▶ correção mínima ──▶ gates locais ──▶ PR + CI ──▶ merge ──▶ pós-merge
  0           1                2                  3              4/5         6
```

### Portão 0 — Issue

Entrada obrigatória de qualquer correção.

- Sintoma observado, com passos de reprodução mínimos.
- Ambiente: commit/versão, modo (`dev`/`full`/prod), SO, Docker/Compose.
- **Critério de aceite verificável** ("o teste X falha hoje e passa depois", não "corrigir o bug").
- Severidade (`sev:1`, `sev:2`, `sev:3`) e área (`area:runtime`, `area:rag`, `area:chat`, …).
- Issue duplicada é fechada com link para a canônica.

Sem reprodução, a issue volta para triagem como **não reproduzido** e não vira PR.

### Portão 1 — Vermelho

Antes de escrever a correção, provar o defeito:

```bash
# na main atualizada, com o teste novo aplicado
python -m pytest -q <caminho/do/teste.py>::<teste>
# esperado: FAILED
```

A saída do teste falhando é anexada na issue (ou no PR, se a issue for antiga).
Se o defeito não reproduz, o problema é de entendimento da issue — pare e volte ao Portão 0.

### Portão 2 — Correção mínima

- Branch criada **a partir de `main` atualizada** (trunk-based; ver `gestao-branches.md`).
- Um único assunto por PR. Se duas issues dependem do mesmo arquivo, PRs separados e
  merge na ordem que evita rebase duplo.
- Teste e correção no mesmo PR. Teste que só cobre caminho feliz não conta.
- Nada de `except Exception: pass`, `MagicMock` em código de produção ou skip de teste
  para "fechar" o PR (ver `docs/standards/python.md`).

### Portão 3 — Gates locais

Rodar antes de abrir o PR e colar a evidência (comando + resultado) no corpo do PR:

```bash
ruff check .
ruff format --check <apps>/ scripts/ conftest.py manage.py
python scripts/lint_ratchet.py
python scripts/validate_traceability.py
python manage.py makemigrations --check --dry-run
uv lock --check
python -m pytest -q <arquivo do fix> <módulo vizinho>
```

Duas ressalvas do ambiente local:

1. **Banco do host ≠ banco do Compose.** O `.env` usa `postgres:5432` (DNS interno do
   Compose). No host, exportar antes dos testes:

   ```bash
   set -a; . ./.env; set +a
   export DATABASE_URL="${DATABASE_URL/@postgres:5432/@127.0.0.1:5433}"
   ```

2. **Teste sem banco isolado quebra na fixture de superuser.** O `conftest.py` abre
   conexão antes do setup do DB de teste. Rode o arquivo junto com um teste `django_db`
   (basta acrescentar `multi_tenant/tests/test_plan_status.py`) ou use `--create-db`.

### Portão 4 — PR

O PR só é avaliável com o template preenchido (`.github/pull_request_template.md`):

- `Closes #N` (fecha) ou `Refs #N` (relaciona, sem fechar).
- **Causa raiz** em uma frase — não a descrição do sintoma.
- **Prova vermelho → verde**: comando e resultado nos dois estados.
- **Arquivos esperados**: lista do que o diff deve tocar.
- Risco, rollback e evidência dos gates.

### Portão 5 — Review e CI

- Pelo menos **1 aprovação** de mantenedor.
- Checks verdes: `Ruff lint + format`, `Deploy (compose e imagem)`, `Testes pytest`.
- Branch atualizada com a `main`; sem force-push em branch compartilhada.
- **PR de fork**: aprovar o run antes de avaliar (`action_required` significa que o CI
  ainda não rodou — não é verde nem vermelho). Ver seção seguinte.

### Portão 6 — Merge e pós-merge

- **Squash merge**, título no padrão conventional (`fix:`, `feat:`, `docs:` …).
- Rodar o teste da correção na `main` recém-mergeada.
- Atualizar matriz de rastreabilidade (`scripts/validate_traceability.py --sync` quando
  houver arquivo novo) e `CHANGELOG.md` se a versão mudar.
- Falha pós-merge → **revert imediato** do merge commit e reabertura da issue.

## Severidade e esteira

| Severidade | Exemplos | Branch | Prazo | Extras |
|---|---|---|---|---|
| **SEV1** | cross-tenant, path traversal, perda de dado, RCE | `hotfix/*` de `main`, mínimo | ≤ 48h | 1 revisor + smoke de release |
| **SEV2** | bug funcional sem perda (dashboard 500, reindexação RAG) | `fix/*` de `main` | próximo ciclo (≤ 5 dias úteis) | gates completos |
| **SEV3** | docs, dívida, cosmético | `docs/*`, `chore/*` | backlog | gates do escopo |

Hotfix que sai de `main` **não** é backportado para `dev`: `dev` é legado (ver
`gestao-branches.md`) e não recebe mais trabalho novo.

## Versionamento e releases

O projeto é uma **aplicação** (`[tool.uv] package = false`), não uma distribuição
instalável. A versão é identificador de release, não de resolução de dependência —
por isso o esquema abaixo não segue semver estrito na casa do patch.

| Versão | Significado |
|---|---|
| `1.2.0` | Pacote de consolidação: correções acumuladas, processo de correção e sincronização de versão. |
| `1.2.1`, `1.2.2`, … | Uma release por correção, **incrementando o patch em 1**. A entrada do `CHANGELOG.md` diz o que foi tratado (issue e/ou PR). |

Regras:

- O patch é **sequencial**, não derivado do número da issue: a ordem de release é a
  ordem de merge, então a numeração é sempre crescente e sem buracos.
- A rastreabilidade fica na entrada do CHANGELOG e no GitHub Release
  ("1.2.3 — throttle ignora X-Forwarded-For (#17, PR #27)"), não no número.
- Correção que não fecha issue (ex.: PR sem issue) também consome um patch.

### Fonte única e sincronia obrigatória

| Arquivo | Papel | Enforçado por |
|---|---|---|
| `pyproject.toml` | **fonte única** (`[project].version`) | `harness_base_pme/versao.py` lê em runtime |
| `.env.example` | modelo de ambiente | `test_versao_esta_documentada_no_env_example` (falha se divergir) |
| `harness_base_pme/settings/base.py` | fallback quando a env não existe | revisão |
| `README.md` | vitrine da versão | revisão |
| `CHANGELOG.md` | histórico | revisão |

### Checklist de release

1. Bump em `pyproject.toml`, `.env.example`, default de `HARNESS_VERSION` e README.
2. Entrada nova no `CHANGELOG.md` com as issues que a versão fecha.
3. `pytest harness_base_pme/tests/test_versao.py` verde.
4. PR de release (`release/<versao>`) com os gates do Portão 3; squash merge.
5. Tag anotada `vX.Y.Z` na `main` + GitHub Release com o texto do CHANGELOG.
6. Build da imagem com `HARNESS_VERSION=X.Y.Z` e smoke de release.



## Contribuição externa (fork)

Teste de terceiro é **insumo válido, prova não**. A aceitação exige reprodução própria:

```bash
gh pr diff <N> > /tmp/pr-<N>.diff
git fetch origin pull/<N>/head:refs/remotes/pr/<N>
git worktree add -f --detach /tmp/wt-<N> main
git -C /tmp/wt-<N> apply /tmp/pr-<N>.diff

# 1. vermelho: reverter só a correção e rodar o teste novo (deve falhar)
# 2. verde: com a correção, rodar o teste novo (deve passar)
# 3. vizinhança: rodar o módulo inteiro, não só o arquivo do PR
```

Checklist de aceite:

- [ ] Vermelho reproduzido no `main` (não no fork).
- [ ] Verde reproduzido com o diff aplicado.
- [ ] Teste cobre a causa, não só o caminho feliz.
- [ ] Sem dependência de infraestrutura que não temos (serviço externo, rede, credencial).
- [ ] Teste no layout atual do repositório.
- [ ] Diff limitado ao assunto declarado.
- [ ] **CLA assinado** (`CLA.md`), condição jurídica para merge de código externo.
- [ ] Run de CI aprovado e verde no PR.

Colaborador com permissão `read` não pode push no repo: o PR vem de fork e a validação
local é o único veredito confiável até o run ser aprovado.

## Proteção de branch (configuração do GitHub)

Estado desejado da `main`:

- Pull request obrigatório, sem push direto e sem force-push.
- Checks obrigatórios: `Ruff lint + format`, `Deploy (compose e imagem)`, `Testes pytest`.
- 1 aprovação mínima; conversas resolvidas antes do merge.
- Branch atualizada antes do merge.

Sem isso, o processo inteiro é opinião: qualquer push direto passa.

## Anti-padrões

| Anti-padrão | Por que quebra |
|---|---|
| PR sem issue | Não há critério de aceite nem rastro de decisão. |
| Teste escrito depois do fix, já verde | Não prova que o defeito existia. |
| Ajustar o teste para passar | Esconde a regressão em vez de corrigi-la. |
| "Já está na main" sem diff comparado | Duplicação silenciosa; fecha issue errada. |
| Merge de PR de fork sem aprovar o run | Gate fantasma: `action_required` não é verde. |
| PR que fecha issue por engano | Ex.: `Closes #13` sem ter implementado o escopo. |
| Correção + refactor no mesmo PR | Review impossível; rollback arrasta o refactor. |

## Anexo — primeira aplicação (2026-12-12)

| Item | Situação apurada |
|---|---|
| PRs #25, #26, #27, #28, #29 | Validadas em worktree (vermelho/verde); mergeáveis após aprovar o CI. |
| Commit local `6adce68` | Válido para #7, #10, #11; #12 parcial (webhook não coberto); **#13 não implementada**. |
| PRs #15, #16 | Obsoletas (`uv.lock` e docs já corrigidos na `main`). |
| PR #6 | Conflitante; a `main` já tem o envelope. Só o delta de padrões HARD/SOFT + `nova_sessao` interessa. |
| PRs #2, #3, #4 | Base `dev`/versões antigas; conteúdo já presente na `main` — extrair apenas deltas reais. |
| Issues #8, #9, #13, #18 | Sem solução pronta; entram pela esteira normal. |
| Issues #14, #23 | Já resolvidas na `main`; fechar com justificativa. |
