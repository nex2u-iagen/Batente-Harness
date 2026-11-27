# Passo 2 — Instalar e configurar a aplicação

Escolha o tipo de instalação antes de continuar.

## Opção A — Modo dev

Esse é o caminho de desenvolvimento local mais simples.

Se o projeto já estiver clonado no computador:

```bash
cd <caminho-do-projeto>
bash scripts/setup_leigo.sh 1
```

Se estiver no novo ambiente, primeiro faça o clone:

```bash
git clone <url-do-repositorio>
cd <nome-do-repositorio>
bash scripts/setup_leigo.sh 1
```

Esse fluxo usa:
- SQLite local
- instalação simples
- foco em rodar a aplicação e testar o uso

## Opção B — Modo full

Esse é o caminho completo da stack do projeto.

Se o projeto já estiver clonado no computador:

```bash
cd <caminho-do-projeto>
bash scripts/setup_leigo.sh 2
```

Se estiver em outro ambiente:

```bash
git clone <url-do-repositorio>
cd <nome-do-repositorio>
bash scripts/setup_leigo.sh 2
```

Esse fluxo usa:
- PostgreSQL
- Redis
- EpochDB (banco único do RAG, serviço `epochdb`)
- DuckDB
- validações automáticas dos serviços

## Atenção importante

> As credenciais do super administrador não têm recuperação.
> Guarde em um lugar seguro: usuário, e-mail e senha.
> Sem essas informações, você pode ficar bloqueado no sistema.

## O que o script faz

- verifica Python e `uv`
- cria o `.env` a partir do exemplo
- instala dependências com `uv sync`
- para o modo full, sobe PostgreSQL, Redis, EpochDB e Phoenix via Docker
- valida PostgreSQL
- valida EpochDB (`GET /health` na rede interna)
- aplica migrações
- cria o super admin em tela

## Casos manuais

### Modo dev manual

```bash
uv sync
cp .env.example .env
uv run python manage.py migrate
uv run python manage.py createsuperuser
```

### Modo full manual

> No modo full, o PostgreSQL fica na rede interna do Docker Compose (sem porta publicada no host). Por isso, migrações e comandos Django devem rodar via `docker compose run --rm migrate ...`.

```bash
cp .env.example .env
# Ajuste .env conforme necessário (senha do banco, hosts, segredos)
docker compose build app
docker compose up -d postgres redis epochdb phoenix
docker compose run --rm migrate python manage.py migrate --noinput
docker compose run --rm migrate python manage.py createsuperuser
docker compose up -d app celery celery-beat
```

## Importante sobre banco e performance

- PostgreSQL é o banco principal do sistema
- o EpochDB é o banco único do RAG (vetor + grafo de triplas)
- DuckDB melhora a análise de dados e consultas pesadas
- as triplas do grafo vivem junto dos chunks no EpochDB

## Próximo passo

Vá para [03-iniciar-aplicacao.md](03-iniciar-aplicacao.md).
