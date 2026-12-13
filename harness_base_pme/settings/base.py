# TRACE: 008-alta-coesao-baixo-acoplamento | Configurações base do projeto Harness Base PME. | sha256:b718e1f4
"""Configurações base do projeto Harness Base PME.

Este módulo é importado pelos ambientes (dev/prod) e centraliza a
configuração compartilhada, incluindo apps, middlewares e integrações.
"""

import json
import logging
from pathlib import Path

import environ


class JSONFormatter(logging.Formatter):
    """Formatter com payload JSON padronizado para auditoria e observabilidade."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "func": record.funcName,
            "line": record.lineno,
        }
        for key in (
            "tenant_id",
            "department_id",
            "session_id",
            "agent_id",
            "trace_id",
            "tool_name",
            "model",
            "status",
            "duration_ms",
            "cost",
            "event_type",
            "request_id",
        ):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


# Caminhos base do projeto
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="troque-por-uma-chave-secreta-forte")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django_extensions",
    "multi_tenant",
    "billing_byok",
    "agente_runtime",
    "contexto",
    "mcp_hub",
    "ferramentas",
    "a2a_hub",
    "permissoes",
    "memoria",
    "memoria_agentica",
    "verificacao",
    "interface_no_code",
    "agent_designer",
    "rag",
    "skills",
    "observabilidade",
    "auditoria",
    "super_admin",
    "plugin",
    "anonimizacao",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise serve os estaticos coletados em STATIC_ROOT: com DEBUG=False
    # o django.contrib.staticfiles nao serve nada e o gunicorn tambem nao (T172).
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # Setup inicial via front-end: redireciona para /super-admin/primeiro-acesso/
    # quando nenhum super user existe (primeira inicializacao).
    "super_admin.middleware.SetupPrimeiroAcessoMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "billing_byok.middleware.TenantGatekeeperMiddleware",
    # Gate da Política de IA: até o tenant publicar a política, toda rota
    # autenticada redireciona para /politica-ia/ (depende do request.tenant
    # do TenantGatekeeperMiddleware, acima).
    "interface_no_code.middleware.PoliticaIAGateMiddleware",
    # CSP só quando o perfil define settings.CSP (produção) — item 25.
    "harness_base_pme.middleware.CabecalhoCSPMiddleware",
]

ROOT_URLCONF = "harness_base_pme.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "interface_no_code" / "templates",
            BASE_DIR / "skills" / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "interface_no_code.context_processors.organograma",
                "interface_no_code.context_processors.shell_prontidao",
                "interface_no_code.context_processors.marca",
            ],
        },
    },
]

WSGI_APPLICATION = "harness_base_pme.wsgi.application"
ASGI_APPLICATION = "harness_base_pme.asgi.application"

DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "interface_no_code" / "static"]

# Uploads de arquivos (pacotes .zip de plugins, etc.).
# Estado de runtime: `media/` esta no .gitignore e no .dockerignore (T179),
# nunca versionado nem embarcado na imagem.
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Django 5.1+: Armazenamento de arquivos estaticos. WhiteNoise comprime e
# cacheia a partir de STATIC_ROOT; em desenvolvimento o dev.py reverte para
# StaticFilesStorage (T172).
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Identidade da marca (Batente) -------------------------------------------
# Nome oficial do produto, slogan fixo e slogan informal (dia a dia).
# Usados em templates via context processor `marca`.
SITE_NOME = "Batente"
SITE_SLOGAN_OFICIAL = "IA que pega no Batente"
SITE_SLOGAN_INFORMAL = "Bora pro batente!"

# Autenticação
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "interface_no_code:home"
LOGOUT_REDIRECT_URL = "login"

# Configuração do Celery
CELERY_BROKER_URL = env("REDIS_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("REDIS_URL", default="redis://localhost:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"

# Automação: varredura de agendamentos a cada minuto (T044).
# Sweeper T126: sessões presas em RUNNING/WAITING_FOR_APPROVAL → FAILED.
CELERY_BEAT_SCHEDULE = {
    "executar-agendamentos": {
        "task": "agente_runtime.tasks.executar_agendamentos",
        "schedule": 60.0,
    },
    "expirar-sessoes-presas": {
        "task": "agente_runtime.tasks.expirar_sessoes",
        "schedule": 300.0,
    },
    # T136: destrói sandboxes provisionadas esquecidas (ciclo de vida da sandbox).
    "limpar-sandboxes-orfas": {
        "task": "permissoes.tasks.limpar_sandboxes_orfas",
        "schedule": 600.0,
    },
    # T144: PENDING órfão (processo morto na indexação) vira FAILED.
    "marcar-rag-pendentes-obsoletos": {
        "task": "rag.tasks.marcar_pendentes_obsoletos",
        "schedule": 600.0,
    },
    # T147: espelho do gasto mensal do tenant (rollover do mês).
    "sincronizar-gastos-mensais": {
        "task": "billing_byok.tasks.sincronizar_gastos_mensais",
        "schedule": 86400.0,
    },
    # T174: conformidade LGPD + PL 2338 diária (anonimização, risco, retenção).
    "compliance-diario": {
        "task": "observabilidade.tasks.compliance_diario",
        "schedule": 86400.0,
    },
    # T184: verificação proativa de sessões ativas (qualidade, PII, custo, compliance).
    # Roda a cada 5 minutos para injetar feedback de correção em sessões RUNNING.
    "varrer-verificacao-proativa": {
        "task": "agente_runtime.tasks.varrer_verificacao_proativa",
        "schedule": 300.0,
    },
    # T185: polling IMAP para gatilho EMAIL de tarefas rotineiras.
    # Roda a cada 5 minutos para ler e-mails não lidos e disparar agendamentos.
    "polling-email-imap": {
        "task": "agente_runtime.tasks.task_polling_email",
        "schedule": 300.0,
    },
    # T186: dreaming diário de memória agêntica (3h da manhã).
    "dreaming-diario": {
        "task": "memoria_agentica.tasks.dreaming_run",
        "schedule": 86400.0,  # uma vez por dia
    },
}

# Configuração de sandbox
SANDBOX_PROVIDER = env("SANDBOX_PROVIDER", default="docker")
SANDBOX_IMAGEM = env("SANDBOX_IMAGEM", default="python:3.11-slim")

# Raiz das sandboxes de arquivo das tools (T135). Configurável para testes e
# para volumes dedicados; o padrão é o bind mount documentado em
# docs/operacao.md (``data/sandbox/<tenant>/<department>``).
SANDBOX_BASE = Path(env("SANDBOX_BASE", default=str(BASE_DIR / "data" / "sandbox")))

# Diretório de locks de arquivos (T135). Mesmo raciocínio de SANDBOX_BASE:
# padrão em ``data/locks`` (chown do init-data em produção), configurável para
# isolar testes em tmp_path.
LOCK_DIR = Path(env("LOCK_DIR", default=str(BASE_DIR / "data" / "locks")))

# Configuração de sandbox VM (provedor "vm")
SANDBOX_VM_HOST = env("SANDBOX_VM_HOST", default="")
SANDBOX_VM_USER = env("SANDBOX_VM_USER", default="")
SANDBOX_VM_KEY_PATH = env("SANDBOX_VM_KEY_PATH", default="")
SANDBOX_VM_PORT = env.int("SANDBOX_VM_PORT", default=22)
SANDBOX_VM_IMAGEM = env("SANDBOX_VM_IMAGEM", default="ubuntu-22.04")

# Domínios permitidos para egress da sandbox
EGRESS_ALLOWED_DOMAINS = env.list(
    "EGRESS_ALLOWED_DOMAINS",
    default=["api.openai.com", "api.anthropic.com", "pypi.org", "files.pythonhosted.org"],
)

# IPs de proxy reverso confiáveis para o throttle de login/registro (#17).
# Vazio (padrão): X-Forwarded-For é ignorado e o IP é o REMOTE_ADDR — sem proxy
# declarado, um cliente não consegue forjar o header e trocar de "IP".
THROTTLE_PROXY_IPS = env.list("THROTTLE_PROXY_IPS", default=[])

# Configuração do Vault (opcional: quando vazio, chaves lidas diretamente do .env)
VAULT_MODE = env("VAULT_MODE", default="")
# Adaptador HashiCorp (KV v2): obrigatorios quando VAULT_MODE=hashicorp.
VAULT_ADDR = env("VAULT_ADDR", default="")
VAULT_TOKEN = env("VAULT_TOKEN", default="")
VAULT_MOUNT = env("VAULT_MOUNT", default="secret")

# Modelo padrao do harness (usado quando o tenant/agente nao tem modelo configurado)
HARNESS_DEFAULT_PROVIDER = env("HARNESS_DEFAULT_PROVIDER", default="openai")
HARNESS_DEFAULT_MODEL = env("HARNESS_DEFAULT_MODEL", default="gpt-4o-mini")
# Versão da imagem/build do Harness Base PME (exibida no sidebar e nas tags Docker).
HARNESS_VERSION = env("HARNESS_VERSION", default="1.2.3")

# Configuração do app de RAG (banco único EpochDB, feature 009)
# Opt-in explícito (T140): sem RAG_HABILITADO=True o chat recusa recuperar
# contexto e informa "RAG desligado" no trace da sessão.
RAG_HABILITADO = env.bool("RAG_HABILITADO", default=False)
MODELO_EMBEDDINGS = env("MODELO_EMBEDDINGS", default="intfloat/multilingual-e5-large")

# EpochDB (feature 009, D5/D-07): EPOCHDB_URL setada = modo remoto (serviço
# próprio no Compose); vazia = modo embarcado (SDK na app, só dev/teste
# single-process — recusado em gunicorn multiprocesso e Celery worker, M08).
EPOCHDB_URL = env("EPOCHDB_URL", default="")
EPOCHDB_STORAGE_DIR = env("EPOCHDB_STORAGE_DIR", default=str(BASE_DIR / "data" / "epochdb"))
EPOCHDB_TIMEOUT = env.int("EPOCHDB_TIMEOUT", default=10)
# Token opcional cliente→wrapper (evolução de auth documentada na interface).
EPOCHDB_TOKEN = env("EPOCHDB_TOKEN", default="")

# Memória agêntica: leitura de compatibilidade da trilha episódica legada.
# Desative após migração idempotente para descontinuar a trilha legada.
MEMORIA_LEGADO_LEITURA_HABILITADA = env.bool("MEMORIA_LEGADO_LEITURA_HABILITADA", default=True)
# Embedder proxy (B2/M04): o epochdb_server chama a app em /internal/embed/.
RAG_EMBED_URL = env("RAG_EMBED_URL", default="")
RAG_EMBED_TOKEN = env("RAG_EMBED_TOKEN", default="")

# Checkpointer durável do LangGraph (SQLite em desenvolvimento; Postgres em produção)
LANGGRAPH_CHECKPOINTER_SQLITE = env(
    "LANGGRAPH_CHECKPOINTER_SQLITE",
    default=str(BASE_DIR / "data" / "langgraph.sqlite3"),
)

# ── ferramentas_os (tools de manipulação de arquivos do SO) ─────────
# Rate limit por sessão: 60 operações/minuto por (tenant_id, session_id),
# armazenado em Redis (compartilhado entre workers Celery/gunicorn).
FERRAMENTAS_OS_RATE_LIMIT_MAX_OPERACOES = env.int(
    "FERRAMENTAS_OS_RATE_LIMIT_MAX_OPERACOES", default=60
)
FERRAMENTAS_OS_RATE_LIMIT_JANELA_SEGUNDOS = env.int(
    "FERRAMENTAS_OS_RATE_LIMIT_JANELA_SEGUNDOS", default=60
)
# Diretório de quarentena para exclusões soft-delete (30 dias) e backup
# automático (7 dias). Fica sob data/, ignorado no Git/imagem.
FERRAMENTAS_OS_QUARANTENIA_DIR = env(
    "FERRAMENTAS_OS_QUARANTENIA_DIR", default=str(BASE_DIR / "data" / "quarentena")
)
FERRAMENTAS_OS_BACKUP_RETENCAO_DIAS = env.int("FERRAMENTAS_OS_BACKUP_RETENCAO_DIAS", default=7)

# ── Observabilidade LLM ─────────────────────────────────────────────
OTEL_HABILITADO = env.bool("OTEL_HABILITADO", default=False)
OTEL_SERVICE_NAME = env("OTEL_SERVICE_NAME", default="harness-base-pme")
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT = env(
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    default="http://localhost:4318/v1/traces",
)

PHOENIX_HABILITADO = env.bool("PHOENIX_HABILITADO", default=False)
PHOENIX_HOST = env("PHOENIX_HOST", default="localhost")
PHOENIX_PORT = env.int("PHOENIX_PORT", default=6006)

# Retencao de dados de observabilidade (dias)
OBSERVABILIDADE_RETENCAO_COMPLETA_DIAS = env.int(
    "OBSERVABILIDADE_RETENCAO_COMPLETA_DIAS", default=90
)
OBSERVABILIDADE_RETENCAO_TOTAL_DIAS = env.int("OBSERVABILIDADE_RETENCAO_TOTAL_DIAS", default=180)

# LGPD (item 32): texto de conversa so entra em log quando True.
# Default False (producao loga so metadados: chars, custo, status);
# dev.py liga para desenvolvimento.
LOG_CONTEUDO_CONVERSA = env.bool("LOG_CONTEUDO_CONVERSA", default=False)

# ── Cache (T178 analogia ao checkpointer: Redis obrigatorio em producao) ──
# Em desenvolvimento/teste usa locmem (apenas para testes de unidade).
# Em producao/staging exige Redis compartilhado entre workers (rate limit,
# deduplicacao de auditoria, idempotencia de gate/broker devem ser globais).
# Nunca use locmem fora de DEBUG: o check de startup em _producao.py recusa.
if DEBUG:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": env("REDIS_URL", default="redis://redis:6379/0"),
        }
    }
