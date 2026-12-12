# TRACE: 008-alta-coesao-baixo-acoplamento | Regras de endurecimento e validação do perfil de produção (T175). | sha256:5b1758bc
"""Regras de endurecimento e validação do perfil de produção (T175).

Módulo sem efeito colateral: define os flags de HTTP/TLS usados pelo
``prod.py`` e a validação que **recusa** configuração insegura. Fica
separado de ``prod.py`` para ser testável sem subir o ambiente de produção
(importar ``prod.py`` executa o guard).
"""

from dataclasses import dataclass

from django.core.exceptions import ImproperlyConfigured

__all__ = [
    "CHAVE_EXEMPLO",
    "CHAVE_MINIMA",
    "CSRF_COOKIE_SECURE",
    "CSP",
    "PerfilHttp",
    "SENHAS_FRACAS",
    "SECURE_CONTENT_TYPE_NOSNIFF",
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    "SECURE_HSTS_SECONDS",
    "SECURE_PROXY_SSL_HEADER",
    "SECURE_REDIRECT_EXEMPT",
    "SECURE_SSL_REDIRECT",
    "SESSION_COOKIE_SECURE",
    "VAULT_MODE_PRODUCAO",
    "X_FRAME_OPTIONS",
    "checar_producao",
    "perfil_http",
]

# ── Endurecimento HTTP/TLS ───────────────────────────────────────────────
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# VAULT_MODE=mock é exclusivo de desenvolvimento. Em produção só é aceito
# "hashicorp" (KV v2 via HashiCorp Vault). Qualquer outro valor (incluindo
# "mock") faz o boot falhar com ImproperlyConfigured (T176).
VAULT_MODE_PRODUCAO = "hashicorp"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# O healthcheck interno fala HTTP puro dentro do container (o TLS fica no
# proxy de borda); sem a isenção o Docker marca o container como unhealthy.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]


# ── Content-Security-Policy (item 25 da auditoria 2.0) ───────────────────
# Enviada pelo harness_base_pme.middleware.CabecalhoCSPMiddleware (só este
# perfil define a constante). O base.html tem scripts inline próprios
# (config do Tailwind e app) por isso 'unsafe-inline' em script-src — trocar
# por nonce/hash é dívida conhecida; as origens externas são exatamente as
# que os templates carregam (Tailwind/htmx/fontes + marked/highlight/DOMPurify no chat).
CSP = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://unpkg.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "upgrade-insecure-requests"
)


# ── Perfil de HTTP/TLS ───────────────────────────────────────────────────
@dataclass(frozen=True)
class PerfilHttp:
    """Flags de cookie, HSTS e CSP coerentes com o modo de transporte.

    Existe para impedir o estado meio-ligado: redirecionamento desligado
    (Compose puro, ``http://localhost:8000``) mas cookie ``Secure`` — o
    navegador descarta o cookie de sessão e o login não persiste —, ou CSP
    com ``upgrade-insecure-requests``, que reescreve ``/static/...`` para
    https e deixa a página sem CSS/JS.

    Attributes:
        redirecionar_https: ``SECURE_SSL_REDIRECT``.
        cookie_seguro: ``SESSION_COOKIE_SECURE``/``CSRF_COOKIE_SECURE``.
        hsts_segundos: ``SECURE_HSTS_SECONDS`` (0 desliga o header).
        hsts_inclui_subdominios: ``SECURE_HSTS_INCLUDE_SUBDOMAINS``.
        hsts_preload: ``SECURE_HSTS_PRELOAD``.
        csp: valor de ``Content-Security-Policy``.
    """

    redirecionar_https: bool
    cookie_seguro: bool
    hsts_segundos: int
    hsts_inclui_subdominios: bool
    hsts_preload: bool
    csp: str


def perfil_http(tls_ativo: bool) -> PerfilHttp:
    """Monta o perfil de transporte a partir de um único interruptor.

    Args:
        tls_ativo: ``True`` quando há proxy TLS na frente (produção real);
            ``False`` para HTTP puro (Compose local, ``localhost:8000``).

    Returns:
        PerfilHttp com todos os flags derivados do mesmo modo.
    """
    if tls_ativo:
        return PerfilHttp(
            redirecionar_https=True,
            cookie_seguro=True,
            hsts_segundos=SECURE_HSTS_SECONDS,
            hsts_inclui_subdominios=SECURE_HSTS_INCLUDE_SUBDOMAINS,
            hsts_preload=SECURE_HSTS_PRELOAD,
            csp=CSP,
        )
    return PerfilHttp(
        redirecionar_https=False,
        cookie_seguro=False,
        hsts_segundos=0,
        hsts_inclui_subdominios=False,
        hsts_preload=False,
        csp=CSP.replace("upgrade-insecure-requests", "").rstrip("; "),
    )


# ── Recusas de configuração insegura ─────────────────────────────────────
CHAVE_MINIMA = 50
CHAVE_EXEMPLO = "troque-por-uma-chave-secreta-forte"
SENHAS_FRACAS = {"harness", "postgres", "admin", "changeme", "senha", "password", "123456"}


def checar_producao(
    *,
    secret_key,
    allowed_hosts,
    databases,
    debug_ambiente,
    sandbox_provider: str = "",
    vault_mode: str = "",
    caches: dict | None = None,
) -> None:
    """Recusa configurações inseguras no startup do servidor de produção.

    Args:
        secret_key: valor de ``SECRET_KEY``.
        allowed_hosts: lista de hosts aceitos.
        databases: dict da conexão ``default`` já parseada.
        debug_ambiente: valor de ``DEBUG`` vindo do ambiente (antes do override).
        sandbox_provider: valor de ``SANDBOX_PROVIDER`` (vazio = não checado).
        vault_mode: valor de ``VAULT_MODE`` (exigido ``hashicorp`` em produção).
        caches: dict de ``CACHES`` a validar. ``None`` (default) desliga a
            checagem, mantendo a função pura e testável sem depender do estado
            global do processo; ``prod.py`` passa ``settings.CACHES``.

    Raises:
        ImproperlyConfigured: com a lista de problemas encontrados.
    """
    problemas: list[str] = []

    if debug_ambiente:
        problemas.append("DEBUG=True no ambiente: em produção o Django serve traceback e segredos.")

    # VAULT_MODE=mock é exclusivo de desenvolvimento (T176).
    modo_vault = str(vault_mode or "").strip().lower()
    if modo_vault == "mock":
        problemas.append(
            "VAULT_MODE=mock é exclusivo de desenvolvimento: em produção configure "
            "VAULT_MODE=hashicorp com VAULT_ADDR e VAULT_TOKEN (segredos de tenant "
            "não podem ser guardados em arquivo local)."
        )
    elif modo_vault not in ("", "hashicorp"):
        problemas.append(f"VAULT_MODE desconhecido: {modo_vault!r}. Use 'hashicorp' em produção.")

    if not secret_key or secret_key == CHAVE_EXEMPLO or len(secret_key) < CHAVE_MINIMA:
        problemas.append(
            f"SECRET_KEY insegura: use uma chave aleatória com {CHAVE_MINIMA}+ caracteres "
            '(gere com `python -c "import secrets; print(secrets.token_urlsafe(64))"`).'
        )

    hosts = [str(h).strip() for h in (allowed_hosts or [])]
    if not hosts:
        problemas.append("ALLOWED_HOSTS vazio: defina os domínios que podem servir a aplicação.")
    elif any(h == "*" or h.startswith("*") for h in hosts):
        problemas.append("ALLOWED_HOSTS com curinga: '*' permite Host header de qualquer origem.")

    engine = str(databases.get("ENGINE", ""))
    if "sqlite" in engine.lower():
        problemas.append("Banco SQLite em produção: configure DATABASE_URL PostgreSQL.")
    else:
        if not databases.get("HOST"):
            problemas.append("Banco sem HOST: configure o host do PostgreSQL.")
        senha = str(databases.get("PASSWORD") or "")
        if not senha:
            problemas.append("Banco sem senha: configure POSTGRES_PASSWORD/DATABASE_URL com senha.")
        elif senha.lower() in SENHAS_FRACAS:
            problemas.append(
                f"Senha de banco-trivial ({senha!r}): troque por uma senha forte antes de subir."
            )

    if str(sandbox_provider or "").strip().lower() == "docker":
        problemas.append(
            "SANDBOX_PROVIDER=docker fora de DEBUG: o sandbox de container não é aceito em "
            "produção (risco de escape). Configure um provedor efêmero (e2b/daytona) ou "
            "desative o sandbox."
        )

    # CACHES: Redis obrigatório em produção (T178, analogia ao checkpointer).
    # O backend chega por parâmetro para manter a função pura: o settings de
    # produção passa ``settings.CACHES`` explicitamente. Sem ``caches`` a
    # checagem é desligada (testes de outras regras não dependem do cache).
    if caches is not None and not debug_ambiente:
        caches_backend = str((caches.get("default") or {}).get("BACKEND", ""))
        if "locmem" in caches_backend:
            problemas.append(
                "CACHES backend é locmem em produção: use Redis compartilhado entre workers "
                "(rate limit, deduplicação de auditoria, idempotência de gate devem ser globais)."
            )

    if problemas:
        raise ImproperlyConfigured(
            "Configuração de produção insegura:\n- " + "\n- ".join(problemas)
        )
