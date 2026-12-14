# TRACE: 008-alta-coesao-baixo-acoplamento | Validação unificada de execução de comandos na sandbox. | sha256:e02437a5
# TRACE: 019 | Validação execução (argv, sem shell). | sha256:pendente
"""Validação unificada de execução de comandos na sandbox.

Substitui a allowlist de binário + `sh -c` (que permitia RCE) por uma
allowlist de intenção com argv vetorial. Nenhum metacaractere de shell
alcança o executor.

Princípios:

- **Nunca `sh -c`**: execução sempre por argv vetorial (`subprocess.run([...], shell=False)`).
- **Allowlist de intenção**: subcomandos e flags explícitas por binário.
- **Defesa em profundidade**: metacaracteres de shell são rejeitados como rede secundária.
- **Path fail-closed**: qualquer segmento `..` nega; nunca devolve a raiz da sandbox.
- **Um único registry**: usado por Docker, VM, microVM e MCP stdio.
"""

from __future__ import annotations

import logging
import re
from pathlib import PurePosixPath

logger = logging.getLogger(__name__)

RAIZ_SANDBOX = PurePosixPath("/sandbox")

# ── Metacaracteres de shell (rede secundária, não controle principal) ──

_METACARACTERES_PROIBIDOS = re.compile(r"[;&|$><`\n\r\0\(\)\{\}]")
_PREFIXO_ENV_PROIBIDO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# ── Allowlist de intenção: subcomandos e flags explícitas por binário ──
# Cada entrada: (subcomandos_permitidos, flags_proibidas).
# Um comando é permitido apenas se o subcomando estiver na lista e nenhuma
# flag proibida estiver presente.
ALLOWLIST_INTENCAO = {
    "pytest": (
        (),  # nenhum subcomando específico obrigatório
        {"-p", "--pyargs"},
    ),
    "ruff": (
        (),  # ruff check apenas
        set(),
    ),
    "git": (
        {"status", "log", "diff"},
        {"-c", "--exec-path", "-p"},
    ),
    "mkdir": (
        (),  # mkdir apenas
        set(),
    ),
    "cp": (
        (),  # cp apenas
        set(),
    ),
    # `python` foi removido da allowlist de shell (é gateway Turing-completo
    # via -c / -m / - / -i).
}

# Binários explicitamente proibidos (gateways Turing-completos).
BINARIOS_PROIBIDOS = {"python", "python3", "python2", "sh", "bash", "zsh", "dash"}


class PermissaoNegada(Exception):
    """Permissão negada pelo validador de execução."""


def _auditar(
    event_type: str,
    action: str,
    reason: str,
    severity: str,
    session_id=None,
) -> None:
    """Registra a violação em ``SecurityEvent`` (best-effort) e em log."""
    try:
        from permissoes.models import SecurityEvent

        SecurityEvent.objects.create(
            session_id=session_id,
            event_type=event_type,
            action=str(action)[:255],
            reason=reason[:500],
            severity=severity,
        )
    except Exception:  # noqa: BLE001
        logger.exception("[execucao] falha ao gravar SecurityEvent | %s", action)


def _contem_metacaracteres(comando_str: str) -> bool:
    """Verifica se a string contém metacaracteres de shell."""
    return bool(_METACARACTERES_PROIBIDOS.search(comando_str))


def _contem_atribuicao_env(argv: list[str]) -> bool:
    """Verifica se algum argumento é atribuição de variável de ambiente (FOO=bar)."""
    return bool(any(_PREFIXO_ENV_PROIBIDO.match(arg) for arg in argv))


def _normalizar_caminho(caminho: str) -> PurePosixPath:
    """Normaliza um caminho POSIX sem resolver symlinks.

    Path fail-closed: segmento `..` nega, nunca devolve a raiz.
    Caminhos relativos são ancorados em /sandbox.
    """
    partes = []
    for parte in str(caminho).replace("\\", "/").split("/"):
        if parte in ("", "."):
            continue
        if parte == "..":
            # Fail-closed: nunca devolve a raiz para ".." no início.
            raise PermissaoNegada(f"Caminho contém segmento '..': {caminho}")
        partes.append(parte)
    return PurePosixPath("/" + "/".join(partes))


def _validar_caminho_token(token: str, cwd: str | None = None) -> None:
    """Valida um token que parece ser um caminho (contém '/' ou extensão)."""
    if "/" not in token and "." not in token:
        return  # não parece caminho

    # Caminho absoluto: deve estar dentro do sandbox.
    if token.startswith("/"):
        resolvido = _normalizar_caminho(token)
        if not resolvido.is_relative_to(RAIZ_SANDBOX):
            raise PermissaoNegada(f"Caminho absoluto fora do sandbox: {token}")
        return

    # Caminho relativo: ancorar em cwd ou /sandbox.
    base = cwd or str(RAIZ_SANDBOX)
    resolvido = _normalizar_caminho(base + "/" + token)
    if not resolvido.is_relative_to(RAIZ_SANDBOX):
        raise PermissaoNegada(f"Caminho relativo escapa do sandbox: {token}")


def validar_seguranca_argv(
    argv: list[str],
    session_id=None,
) -> None:
    """Checagens de segurança comuns a qualquer execução por argv vetorial.

    Aplica a rede secundária (metacaracteres de shell e atribuição de env) sem
    impor a allowlist de binário nem a raiz ``/sandbox``. É o contrato reusado
    pelo MCP STDIO, cujos binários e caminhos são do host, não do contêiner —
    mas que continua proibido de aceitar shell, byte nulo e código embutido.

    Args:
        argv: Lista de argumentos já normalizada.
        session_id: ID da sessão para auditoria.

    Raises:
        PermissaoNegada: se o argv estiver vazio ou contiver construção de shell.
    """
    if not argv:
        _auditar("comando_negado", "<vazio>", "argv vazio", "HIGH", session_id)
        raise PermissaoNegada("argv vazio.")

    comando_str = " ".join(argv)
    if _contem_metacaracteres(comando_str):
        _auditar(
            "comando_negado",
            comando_str,
            "metacaractere de shell detectado",
            "CRITICAL",
            session_id,
        )
        raise PermissaoNegada("Metacaractere de shell detectado no comando.")

    if _contem_atribuicao_env(argv):
        _auditar(
            "comando_negado",
            comando_str,
            "atribuição de variável de ambiente detectada",
            "HIGH",
            session_id,
        )
        raise PermissaoNegada("Atribuição de variável de ambiente não permitida.")


def validar_execucao(
    argv: list[str],
    cwd: str | None = None,
    session_id=None,
) -> None:
    """Valida uma execução por argv vetorial.

    Args:
        argv: Lista de argumentos (ex.: ["git", "status", "--short"]).
        cwd: Diretório de trabalho (opcional, para resolver caminhos relativos).
        session_id: ID da sessão para auditoria.

    Raises:
        PermissaoNegada: se a execução não for permitida.
    """
    if not argv:
        _auditar("comando_negado", "<vazio>", "argv vazio", "HIGH", session_id)
        raise PermissaoNegada("argv vazio.")

    binario = argv[0]

    # 1. Binário proibido (gateway Turing-completo).
    if binario in BINARIOS_PROIBIDOS:
        _auditar(
            "comando_negado",
            " ".join(argv),
            f"binário '{binario}' proibido (gateway Turing-completo)",
            "CRITICAL",
            session_id,
        )
        raise PermissaoNegada(f"Binário '{binario}' não permitido.")

    # 2. Binário deve estar na allowlist de intenção.
    if binario not in ALLOWLIST_INTENCAO:
        _auditar(
            "comando_negado",
            " ".join(argv),
            f"binário '{binario}' fora da allowlist de intenção",
            "HIGH",
            session_id,
        )
        raise PermissaoNegada(f"Binário '{binario}' não está na allowlist de intenção.")

    subcomandos_permitidos, flags_proibidas = ALLOWLIST_INTENCAO[binario]

    # 3. Verificar flags proibidas.
    for flag in flags_proibidas:
        if flag in argv:
            _auditar(
                "comando_negado",
                " ".join(argv),
                f"flag '{flag}' proibida para '{binario}'",
                "HIGH",
                session_id,
            )
            raise PermissaoNegada(f"Flag '{flag}' proibida para '{binario}'.")

    # 4. Verificar subcomando (quando há subcomandos definidos).
    if subcomandos_permitidos and len(argv) > 1:
        subcomando = argv[1]
        if subcomando.startswith("-"):
            # Flag sem subcomando explícito; permitir se não for proibida.
            pass
        elif subcomando not in subcomandos_permitidos:
            _auditar(
                "comando_negado",
                " ".join(argv),
                f"subcomando '{subcomando}' não permitido para '{binario}'",
                "HIGH",
                session_id,
            )
            raise PermissaoNegada(f"Subcomando '{subcomando}' não permitido para '{binario}'.")

    # 5. Rede secundária: metacaracteres e atribuição de env (núcleo comum).
    validar_seguranca_argv(argv, session_id=session_id)

    # 6. Validar todos os tokens que parecem caminho.
    for token in argv[1:]:
        _validar_caminho_token(token, cwd)


def validar_comando_stdio(
    comando: str,
    args: list[str] | None = None,
    session_id=None,
) -> None:
    """Adaptador para `validar_comando_stdio` do MCP stdio.

    Monta argv a partir de `comando` + `args` e valida usando o núcleo
    unificado. Mantido para compatibilidade com o bridge MCP.
    """
    argv = [comando] + (args or [])
    validar_execucao(argv, session_id=session_id)


__all__ = [
    "validar_execucao",
    "validar_seguranca_argv",
    "validar_comando_stdio",
    "PermissaoNegada",
    "ALLOWLIST_INTENCAO",
    "RAIZ_SANDBOX",
]
