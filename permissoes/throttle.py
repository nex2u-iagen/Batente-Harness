# TRACE: 008-alta-coesao-baixo-acoplamento | Limite de tentativas por IP (login e registro) — item 23 da auditoria 2.0. | sha256:6ab8b238
"""Limite de tentativas por IP (login e registro) — item 23 da auditoria 2.0.

Contador em ``django.core.cache`` (LocMem no padrão; Redis se configurado) —
sem dependência externa. Política: 5 tentativas a cada 5 minutos por IP e
namespace; o sucesso zera a contagem. Falha de cache nunca derruba a
autenticação: o helper é best-effort e registra em log.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest

logger = logging.getLogger(__name__)

#: (namespace) -> (máximo de tentativas, janela em segundos)
LIMITES: dict[str, tuple[int, int]] = {
    "login": (5, 300),
    "registro": (5, 300),
}


def _proxies_confiaveis() -> frozenset[str]:
    """IPs de proxy confiável (``settings.THROTTLE_PROXY_IPS``).

    Vazio (padrão): o ``X-Forwarded-For`` é ignorado — um cliente pode forjar
    o header e burlar o throttle (#17). Em produção atrás de proxy, declare os
    IPs em ``THROTTLE_PROXY_IPS`` (``.env``).
    """
    return frozenset(getattr(settings, "THROTTLE_PROXY_IPS", ()) or ())


def ip_do_request(request: HttpRequest) -> str:
    """IP do cliente para a chave do throttle.

    Por padrão usa ``REMOTE_ADDR``: confiar em ``X-Forwarded-For`` sem proxy
    confiável deixa o cliente renovar o próprio IP a cada request e burlar o
    lockout (#17). Com ``THROTTLE_PROXY_IPS`` configurado, o XFF é aceito
    apenas quando o request veio de um proxy da lista, e o IP cliente é o
    primeiro hop à direita que não seja proxy confiável (XFF é
    client-controlled até o último proxy).
    """
    remoto = request.META.get("REMOTE_ADDR", "desconhecido")
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    proxies = _proxies_confiaveis()
    if xff and remoto in proxies:
        # Da direita para a esquerda: o último hop é o mais confiável
        # (anexado pelo proxy que vemos); proxies confiáveis anteriores
        # também são descartados.
        for candidato in reversed([p.strip() for p in xff.split(",") if p.strip()]):
            if candidato not in proxies:
                return candidato
    return remoto


def _chave(namespace: str, ip: str) -> str:
    return f"throttle:{namespace}:{ip}"


def tentativa_permitida(namespace: str, ip: str) -> bool:
    """Registra uma tentativa e diz se ela cabe no limite do namespace.

    Args:
        namespace: identificador da política (``login``/``registro``).
        ip: endereço do cliente.

    Returns:
        ``True`` se a tentativa está dentro do limite; ``False`` se estourou
        (nada além do contador muda — o chamador deve responder 429).
    """
    max_tentativas, janela = LIMITES.get(namespace, (5, 300))
    chave = _chave(namespace, ip)
    try:
        cache.add(chave, 0, timeout=janela)
        total = cache.incr(chave)
    except Exception:
        logger.exception("throttle indisponivel | namespace=%s | ip=%s", namespace, ip)
        return True  # fail-open: indisponibilidade de cache não bloqueia login
    if total > max_tentativas:
        logger.warning("throttle estourado | namespace=%s | ip=%s | total=%s", namespace, ip, total)
        return False
    return True


def limpar_tentativas(namespace: str, ip: str) -> None:
    """Zera o contador (sucesso legítimo)."""
    try:
        cache.delete(_chave(namespace, ip))
    except Exception:
        logger.exception("throttle: falha ao limpar | namespace=%s | ip=%s", namespace, ip)
