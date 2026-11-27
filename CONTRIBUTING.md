# Contribuindo com o Batente / Harness Base PME

Obrigado por contribuir. Este projeto está em **piloto público**; contribuições pequenas, bem testadas e com contexto claro são as mais fáceis de revisar.

## Antes de começar

- Leia o [`README.md`](README.md) e o [`docs/setup-leigo/README.md`](docs/setup-leigo/README.md).
- Leia os padrões do projeto: [`docs/standards/python.md`](docs/standards/python.md) e [`docs/standards/cicd.md`](docs/standards/cicd.md).
- Para vulnerabilidades, **não** abra issue pública: veja [`SECURITY.md`](SECURITY.md).

## Ambiente de desenvolvimento

```bash
git clone <url-do-repositorio>
cd harness-pme
bash scripts/setup_leigo.sh 1
uv run python manage.py runserver 127.0.0.1:8000
```

Para stack completa, use `bash scripts/setup_leigo.sh 2` (Docker).

## Fluxo de contribuição

> Modelo de branches: [`docs/governanca/gestao-branches.md`](docs/governanca/gestao-branches.md). Resumo: `main` estável, `dev` integração, trabalho em `feat/*`/`fix/*`.

1. Atualize sua base: `git fetch origin` e crie a branch a partir de `dev` (ou `main` para hotfix/docs de piloto, conforme o caso).
2. Nomeie a branch por escopo: `feat/<escopo>`, `fix/<escopo>`, `docs/<escopo>`, `chore/<escopo>`.
3. Faça mudanças pequenas e focadas.
4. Rode os gates locais do escopo alterado.
5. Abra PR com contexto, risco, validação e evidência. PR para `dev` por padrão; PR para `main` só quando for release/hotfix/doc de piloto aprovada.

## Gates locais

```bash
uv run ruff check .
uv run ruff format --check .
uv run python -m pytest -q          # ou escopo do PR
uv run python manage.py makemigrations --check
```

Se alterar Docker/Compose/deploy, valide também:

```bash
docker compose config
```

## Padrões importantes

- **Sem segredos no git:** `.env`, `.vault/`, chaves, dumps, dados de `data/`.
- **Multi-tenant:** toda query/lista deve ser escopada por tenant.
- **Python:** type hints em funções públicas, docstrings de módulo, `logging`, sem `except Exception: pass` silencioso.
- **Testes:** prefira `pytest`; não use `unittest.mock` em código de produção.
- **UI:** texto visível em pt-BR, com acentuação correta.

## Commits e PR

- Commits: Conventional Commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`).
- PR deve incluir: problema, mudança, risco, como validar, e evidência (logs/testes).
- Não faça push direto na `main`.

## Relato de bugs e pedidos

- Bugs: use o template de bug e inclua passos de reprodução, logs sem segredos e versão/commit.
- Features: descreva o problema de negócio, escopo, risco e critério de aceite.