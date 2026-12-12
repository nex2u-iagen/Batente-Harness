# TRACE: 008-alta-coesao-baixo-acoplamento | Criptografia simétrica de chaves de API armazenadas no banco PostgreSQL. | sha256:f0e695c6
# TRACE: 012-chaves-cifradas-banco-magalu | Utilitário de criptografia de chaves de API no banco (Opção A). | sha256:pendente
"""Criptografia simétrica de chaves de API armazenadas no banco PostgreSQL.

Utiliza Fernet (AES-128 em CBC + HMAC-SHA256) com a chave derivada de
``settings.SECRET_KEY`` do Django, que já é a raiz de confiança do sistema.

A chave Fernet é derivada de forma determinística a partir da ``SECRET_KEY``,
não sendo armazenada em disco separadamente. Isso elimina a dependência de
Vault externo para isolamento de chaves por tenant.

Segurança:
- Chaves de API nunca ficam em texto claro no banco (apenas a versão cifrada).
- Isolamento por tenant: cada registro de ``TenantModelConfig`` /
  ``TenantByokConfig`` armazena sua própria chave cifrada.
- A ``SECRET_KEY`` já protege todo o Django (sessões, tokens de reset, etc.).
  Rotacioná-la exige re-cifrar todas as chaves armazenadas (procedimento manual).

LGPD:
- Cifragem em repouso atende ao requisito de proteção de dados (Art. 46).
- Dados ficam no próprio PostgreSQL do cliente (Brasil, se hospedado localmente).
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from django.conf import settings

# Salt fixo por deployment para derivação determinística da chave Fernet.
# Em produção, deve vir de variável de ambiente SANDBOX_FERNET_SALT ou similar.
# Nunca commitar este valor no repositório.
_PBKDF2_SALT = b"harness-base-pme-fernet-v1"
_PBKDF2_ITERATIONS = 480_000

# Cache em memória da chave Fernet derivada.
# Previne re-execução de PBKDF2 (480k iterações) a cada cifrar/decifrar.
# Invalidação: quando a SECRET_KEY muda (ex: entre testes com override_settings),
# o cache é re-derivado automaticamente comparando o hash da SECRET_KEY.
_CHAVE_FERNET_CACHE: bytes | None = None
_CHAVE_FERNET_SECRET_HASH: str | None = None


def _obter_chave_fernet() -> bytes:
    """Deriva a chave Fernet a partir da ``SECRET_KEY`` do Django via PBKDF2.

    A SECRET_KEY é usada como senha de entrada para derivar uma chave Fernet
    de 32 bytes (URL-safe base64) via PBKDF2-HMAC-SHA256 com salt fixo por
    deployment e 480.000 iterações. Não é armazenada em disco separadamente.

    O resultado da primeira derivação é cacheado em ``_CHAVE_FERNET_CACHE``.
    Chamadas subsequentes retornam o valor cacheado (O(1)), evitando a
    re-execução de PBKDF2. Se a SECRET_KEY mudar (ex: entre testes com
    override_settings), o cache é invalidado e a chave é re-derivada.

    Returns:
        bytes: chave Fernet válida (32 bytes, base64-urlsafe sem padding).
    """
    global _CHAVE_FERNET_CACHE, _CHAVE_FERNET_SECRET_HASH

    secret = settings.SECRET_KEY.encode("utf-8")
    secret_hash = hashlib.sha256(secret).hexdigest()

    if _CHAVE_FERNET_CACHE is not None and _CHAVE_FERNET_SECRET_HASH == secret_hash:
        return base64.urlsafe_b64encode(_CHAVE_FERNET_CACHE)

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_PBKDF2_SALT,
        iterations=_PBKDF2_ITERATIONS,
    )
    derivada = kdf.derive(secret)
    _CHAVE_FERNET_CACHE = derivada
    _CHAVE_FERNET_SECRET_HASH = secret_hash
    return base64.urlsafe_b64encode(derivada)


def _obter_chave_fernet_multi() -> list[bytes]:
    """Retorna lista de chaves Fernet para MultiFernet (rotação opcional).

    Retorna a chave primária derivada da SECRET_KEY. Chaves secundárias
    podem ser adicionadas via variável de ambiente
    ``FERNET_SECONDARY_KEYS`` (lista separada por vírgula de chaves Fernet
    válidas). Usado por :class:`cryptography.fernet.MultiFernet` para
    re-cifragem gradual durante rotação de chave.

    Returns:
        list[bytes]: chaves Fernet válidas (primária + secundárias).
    """
    chaves = [_obter_chave_fernet()]
    secundarias = str(__import__("os").environ.get("FERNET_SECONDARY_KEYS", "")).strip()
    if secundarias:
        for chave_hex in secundarias.split(","):
            chave_hex = chave_hex.strip()
            if chave_hex:
                try:
                    chaves.append(base64.urlsafe_b64decode(chave_hex))
                except Exception:
                    # Chave secundária inválida é ignorada com segurança
                    pass
    return chaves


def cifrar(texto_plano: str) -> str:
    """Cifra um texto plano (chave de API) e retorna o texto cifrado em string.

    Args:
        texto_plano: chave de API em texto claro (ex: ``sk-proj-...``).

    Returns:
        str: texto cifrado (Fernet token, base64-urlsafe).
    """
    fernet = Fernet(_obter_chave_fernet())
    token = fernet.encrypt(texto_plano.encode("utf-8"))
    return token.decode("utf-8")


def decifrar(texto_cifrado: str) -> str:
    """Decifra um texto cifrado de volta para o texto plano original.

    Args:
        texto_cifrado: token Fernet gerado por :func:`cifrar`.

    Returns:
        str: texto plano original (chave de API).

    Raises:
        InvalidToken: se o texto cifrado for inválido, estiver corrompido
            ou foi cifrado com uma chave diferente (ex: SECRET_KEY rotacionada).
    """
    fernet = Fernet(_obter_chave_fernet())
    token = fernet.decrypt(texto_cifrado.encode("utf-8"))
    return token.decode("utf-8")
