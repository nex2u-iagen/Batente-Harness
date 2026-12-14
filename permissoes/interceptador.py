# TRACE: 008-alta-coesao-baixo-acoplamento | Interceptador de permissões do zero-trust. | sha256:2cc20ae9
# TRACE: 019 | Interceptador — delega para permissoes.execucao. | sha256:pendente
"""Interceptador de permissões do zero-trust.

Valida comandos e caminhos antes da execução na sandbox, delegando a
validação de execução para o núcleo unificado em ``permissoes.executar``.

Mantém a interface pública para compatibilidade com chamadores existentes.
"""

from __future__ import annotations

import logging
import shlex
from pathlib import PurePosixPath

from permissoes.execucao import RAIZ_SANDBOX, PermissaoNegada, validar_execucao
from permissoes.models import SecurityEvent

logger = logging.getLogger(__name__)


def _auditar(
    event_type: str,
    action: str,
    reason: str,
    severity: str,
    session_id=None,
) -> None:
    """Registra a violação em ``SecurityEvent`` (best-effort) e em log."""
    try:
        SecurityEvent.objects.create(
            session_id=session_id,
            event_type=event_type,
            action=str(action)[:255],
            reason=reason[:500],
            severity=severity,
        )
    except Exception:  # noqa: BLE001
        logger.exception("[interceptador] falha ao gravar SecurityEvent | %s", action)


def normalizar_argv(comando) -> list[str]:
    """Converte um comando em argv vetorial, sem passar por shell.

    Args:
        comando: string (com quoting opcional) ou sequência de argumentos.

    Returns:
        Lista de argumentos pronta para ``validar_execucao`` e ``subprocess``.

    Raises:
        PermissaoNegada: tipo inválido, quoting malformado ou comando vazio.
    """
    if isinstance(comando, str):
        try:
            argv = shlex.split(comando)
        except ValueError as exc:
            raise PermissaoNegada(f"Comando malformado: {exc}") from exc
    elif isinstance(comando, (list, tuple)):
        argv = [str(token) for token in comando]
    else:
        raise PermissaoNegada("Comando inválido.")

    if not argv:
        raise PermissaoNegada("Comando vazio.")
    return argv


class InterceptadorDePermissoes:
    """Valida comandos e caminhos antes da execução na sandbox."""

    @staticmethod
    def validar_comando(comando, session_id=None):
        """Bloqueia comandos fora da allowlist de intenção.

        Aceita string (dividida com ``shlex``, preservando quoting) ou uma
        sequência de argumentos já vetorial. Delega para
        ``permissoes.execucao.validar_execucao``.

        Raises:
            PermissaoNegada: comando vazio, malformado ou fora da allowlist.
        """
        try:
            argv = normalizar_argv(comando)
        except PermissaoNegada as exc:
            _auditar(
                "comando_negado",
                comando,
                str(exc),
                "HIGH",
                session_id,
            )
            raise

        validar_execucao(argv, session_id=session_id)
        return True

    @staticmethod
    def validar_caminho(caminho, session_id=None):
        """Bloqueia path traversal: qualquer segmento ``..`` nega."""
        if not isinstance(caminho, str):
            raise PermissaoNegada("Caminho inválido.")

        try:
            resolvido = _normalizar_caminho(caminho)
        except PermissaoNegada:
            _auditar(
                "path_traversal",
                caminho,
                f"caminho fora da raiz da sandbox: {caminho}",
                "CRITICAL",
                session_id,
            )
            raise

        if not resolvido.is_relative_to(RAIZ_SANDBOX):
            _auditar(
                "path_traversal",
                caminho,
                f"caminho fora da raiz da sandbox: {resolvido}",
                "CRITICAL",
                session_id,
            )
            raise PermissaoNegada(f"Caminho fora da sandbox: {caminho}")
        return resolvido


def _normalizar_caminho(caminho: str) -> PurePosixPath:
    """Normaliza um caminho POSIX com fail-closed para segmento '..'."""
    partes = []
    for parte in str(caminho).replace("\\", "/").split("/"):
        if parte in ("", "."):
            continue
        if parte == "..":
            raise PermissaoNegada(f"Caminho contém segmento '..': {caminho}")
        partes.append(parte)
    return PurePosixPath("/" + "/".join(partes))
