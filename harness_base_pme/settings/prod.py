# TRACE: 008-alta-coesao-baixo-acoplamento | Configuração do ambiente de produção. | sha256:de9e3258
"""Configuração do ambiente de produção.

Aplica as regras de endurecimento de ``_producao`` e **falha no startup**
quando a configuração é insegura (chave fraca, hosts curinga, SQLite ou
senha trivial). O objetivo é nunca abrir um servidor com as credenciais de
exemplo do repositório.
"""

from ._producao import *  # noqa: F401,F403
from ._producao import checar_producao, perfil_http
from .base import *  # noqa: F401,F403
from .base import (
    CACHES,
    DATABASES,
    SANDBOX_PROVIDER,
    VAULT_MODE,
)  # import explícito: F405 se vier do star import

# Valor herdado do base (reflete o env DEBUG) — o guard abaixo recusa DEBUG=True.
_DEBUG_AMB = DEBUG

DEBUG = False

# O app espera TLS terminado por um proxy na frente (SECURE_PROXY_SSL_HEADER).
# Sem proxy, o Compose puro é HTTP e TODO request vira 301 para https — por isso
# o redirecionamento é configurável, com default LIGADO (não se perde a garantia).
#
# SECURE_SSL_REDIRECT é o interruptor único do conjunto: desligado (HTTP local),
# cookies `Secure` e HSTS caem junto e a CSP perde `upgrade-insecure-requests` —
# sem isso o navegador descarta o cookie de sessão e reescreve `/static/...`
# para https, quebrando login e estáticos em `http://localhost:8000`.
_PERFIL_HTTP = perfil_http(env.bool("SECURE_SSL_REDIRECT", default=True))
SECURE_SSL_REDIRECT = _PERFIL_HTTP.redirecionar_https
SESSION_COOKIE_SECURE = _PERFIL_HTTP.cookie_seguro
CSRF_COOKIE_SECURE = _PERFIL_HTTP.cookie_seguro
SECURE_HSTS_SECONDS = _PERFIL_HTTP.hsts_segundos
SECURE_HSTS_INCLUDE_SUBDOMAINS = _PERFIL_HTTP.hsts_inclui_subdominios
SECURE_HSTS_PRELOAD = _PERFIL_HTTP.hsts_preload
CSP = _PERFIL_HTTP.csp


checar_producao(
    secret_key=SECRET_KEY,
    allowed_hosts=ALLOWED_HOSTS,
    databases=DATABASES["default"],
    debug_ambiente=_DEBUG_AMB,
    sandbox_provider=SANDBOX_PROVIDER,
    vault_mode=VAULT_MODE,
    caches=CACHES,
)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "harness_base_pme.settings.base.JSONFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        }
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
