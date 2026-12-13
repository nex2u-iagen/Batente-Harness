# Harness Base PME - Dockerfile
# Multi-stage build para produção
#
# Build:   DOCKER_BUILDKIT=1 docker build -t harness-base-pme:1.2.3 .
# Produção: cp .env.producao .env && edite os segredos antes de subir.

# ── Stage 1: Builder ──────────────────────────────────────────────
FROM python:3.14-slim AS builder

# hnswlib (dependência do EpochDB) compila do sdist. Sem HNSWLIB_NO_NATIVE o
# binário sai com -march=native e a imagem quebra (SIGSEGV/Illegal instruction)
# em host com CPU diferente de quem buildou (T183).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    HNSWLIB_NO_NATIVE=1

# Instala dependências do sistema mínimas para compilar wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Instala uv para gerenciamento de dependências
RUN pip install uv

# Cria diretório de trabalho
WORKDIR /app

# Copia apenas arquivos de dependência para aproveitar cache de layer
COPY pyproject.toml uv.lock ./

# Instala dependências do projeto (sem dev, sem o próprio projeto)
RUN uv sync --frozen --no-dev --no-install-project

# ── Stage 2: Runtime ──────────────────────────────────────────────
FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=harness_base_pme.settings.prod \
    PYTHONPATH=/app \
    PATH="/app/.venv/bin:$PATH"

# Instala apenas libpq5 (cliente PostgreSQL) e curl para healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Cria usuário não-root
RUN groupadd -r harness && useradd -r -g harness -d /app -s /sbin/nologin harness

# Cria diretório de trabalho
WORKDIR /app

# Copia dependências do builder
COPY --from=builder /app/.venv /app/.venv

# Copia código da aplicação (exceto itens grandes listados no .dockerignore)
COPY . .

# Coleta estáticos para o WhiteNoise servir em produção (T172).
# Roda com o perfil dev pois collectstatic não precisa de banco nem segredos.
RUN DJANGO_SETTINGS_MODULE=harness_base_pme.settings.dev \
    python manage.py collectstatic --noinput --clear

# Ajusta permissões
RUN chown -R harness:harness /app

# Usuário não-root
USER harness

# Porta da aplicação
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health/ || exit 1

# Comando padrão
CMD ["gunicorn", "harness_base_pme.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "4", \
     "--threads", "2", \
     "--timeout", "120", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
