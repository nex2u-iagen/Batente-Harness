# TRACE: 008-alta-coesao-baixo-acoplamento | Validação de comandos MCP STDIO e isolamento de ambiente do subprocesso (T133). | sha256:96ae1a0d
# TRACE: 008 | Validação MCP STDIO e isolamento de ambiente subprocesso (T133). | sha256:983326b0
"""Validação de comandos MCP STDIO e isolamento de ambiente do subprocesso (T133).

Servidores MCP STDIO são processos filhos do host: sem validação, qualquer
``command`` gravado no banco (ou enviado no preview) vira execução arbitrária
no servidor. Este módulo é a **allowlist única** compartilhada por
``mcp_hub`` e ``ferramentas`` (um registry por conceito — nada de regra
duplicada em cada bridge) e também monta o ambiente mínimo do processo
filho: nenhum segredo do Django/vault/BYOK vaza para o MCP server.

Toda negação é auditável via ``SecurityEvent(event_type="comando_negado")``
e log de warning. A gravação do evento é best-effort: uma falha de banco
não pode mascarar o próprio bloqueio (o ``raise`` acontece sempre).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence

from permissoes.execucao import PermissaoNegada, validar_seguranca_argv

logger = logging.getLogger(__name__)

#: Binários aceitos como host MCP STDIO (basename do ``command``).
COMANDOS_MCP_PERMITIDOS: frozenset[str] = frozenset(
    {
        "npx",
        "uvx",
        "uv",
        "node",
        "deno",
        "python",
        "python3",
    }
)

#: Intérpretes da allowlist: só aceitam script/módulo no argv, nunca código
#: embutido (``-c``/``--eval``) nem REPL sem argumentos (item 18 da
#: auditoria 2.0 — defesa em profundidade além do preset-only na interface).
INTERPRETADORES_MCP: frozenset[str] = frozenset({"python", "python3", "node", "deno"})

#: Args que embutem código no próprio argv, por binário.
_ARGS_CODIGO_EMBUTIDO: dict[str, frozenset[str]] = {
    "python": frozenset({"-c", "-"}),
    "python3": frozenset({"-c", "-"}),
    "node": frozenset({"-e", "--eval", "-p", "--print"}),
    "deno": frozenset({"--eval"}),
}

#: Variáveis de ambiente herdados pelo subprocesso MCP (superset do default
#: do SDK ``mcp`` + locale/TMP/venv/CA — nunca chaves de segredo).
CHAVES_ENV_MCP: frozenset[str] = frozenset(
    {
        # default do SDK mcp (POSIX)
        "HOME",
        "LOGNAME",
        "PATH",
        "SHELL",
        "TERM",
        "USER",
        # locale/temp/venv
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TZ",
        "TMPDIR",
        "TEMP",
        "TMP",
        "VIRTUAL_ENV",
        "PYTHONPATH",
        "PYTHONHOME",
        # cadeias de confiança TLS (não são segredos)
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "CURL_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
    }
)


class ComandoMcpBloqueado(Exception):
    """Comando/args de servidor MCP STDIO fora da allowlist."""


def _auditar_negacao(command: str, motivo: str) -> None:
    """Registra a negação em ``SecurityEvent`` (best-effort) e em log."""
    logger.warning("[mcp-stdio] comando bloqueado | %s | %s", command, motivo)
    from permissoes.models import SecurityEvent

    try:
        SecurityEvent.objects.create(
            event_type="comando_negado",
            action=str(command)[:255],
            reason=motivo[:500],
            severity="HIGH",
        )
    except Exception:
        # Auditoria best-effort: o bloqueio abaixo precisa acontecer mesmo
        # com o banco indisponível (falha logada, nunca silenciosa).
        logger.exception("[mcp-stdio] falha ao gravar SecurityEvent | %s", command)


def _bloquear(command: str, motivo: str) -> None:
    _auditar_negacao(command, motivo)
    raise ComandoMcpBloqueado(f"Comando MCP STDIO bloqueado: {motivo}.")


def validar_comando_stdio(command: object, args: object = None) -> None:
    """Valida ``command``/``args`` de um servidor MCP STDIO antes do spawn.

    Regras (fail-closed):
        1. ``command`` é string não vazia, token único (sem espaços) e sem
           byte nulo ou segmentos ``..``;
        2. o basename está em ``COMANDOS_MCP_PERMITIDOS``;
        3. ``args`` (se presente) é lista/tupla de strings sem byte nulo;
        4. intérpretes (``python``/``node``/``deno``) exigem script/módulo:
           recusa código embutido (``-c``, ``--eval``, ``deno eval``...) e
           REPL sem argumentos.

    Args:
        command: binário informado no connector/preview.
        args: lista de argumentos do binário.

    Raises:
        ComandoMcpBloqueado: se qualquer regra falhar (auditado).
    """
    if not isinstance(command, str) or not command.strip():
        _bloquear(str(command), "comando vazio ou não textual")
    comando = command.strip()
    if "\x00" in comando:
        _bloquear(comando, "comando contém byte nulo")
    if len(comando.split()) != 1:
        _bloquear(comando, "comando deve ser um único token (sem espaços)")
    if "/" in comando and ".." in comando.split("/"):
        _bloquear(comando, "comando contém segmento '..'")
    binario = os.path.basename(comando)
    if binario not in COMANDOS_MCP_PERMITIDOS:
        _bloquear(comando, f"binário '{binario}' fora da allowlist de MCP STDIO")
    if binario in INTERPRETADORES_MCP and not args:
        _bloquear(comando, "intérprete sem script/módulo (REPL) não é permitido")
    if args is None:
        return
    if isinstance(args, str) or not isinstance(args, Sequence):
        _bloquear(comando, "args deve ser uma lista de strings")
    args_codigo = _ARGS_CODIGO_EMBUTIDO.get(binario, frozenset())
    for arg in args:  # type: ignore[union-attr]
        if not isinstance(arg, str):
            _bloquear(comando, "args deve conter apenas strings")
        if "\x00" in arg:
            _bloquear(comando, "args contém byte nulo")
        if arg in args_codigo:
            _bloquear(comando, f"arg '{arg}' embute código no {binario} (recusado)")
    if binario == "deno" and args and args[0] == "eval":  # type: ignore[union-attr]
        _bloquear(comando, "'deno eval' executa código arbitrário (recusado)")

    # Camada adicional de defesa em profundidade: núcleo unificado de
    # segurança de argv (metacaracteres de shell e atribuição de env). A
    # allowlist de binário e a raiz de caminho do núcleo NÃO se aplicam aqui:
    # o MCP já tem allowlist própria (mais restrita) e opera com caminhos do
    # host, não com o ``/sandbox`` do contêiner.
    try:
        validar_seguranca_argv([comando, *(list(args) if args else [])])
    except PermissaoNegada as exc:
        _bloquear(comando, f"núcleo unificado rejeitou: {exc}")


def env_mcp_isolado(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Monta o ambiente mínimo do subprocesso MCP STDIO.

    Parte de ``os.environ`` (ou de ``base``) e mantém apenas
    ``CHAVES_ENV_MCP`` — segredos (``DJANGO_SECRET_KEY``, ``DATABASE_URL``,
    chaves LLM/vault) nunca alcançam o processo filho.

    Args:
        base: mapa de origem alternativo (padrão: ``os.environ``).

    Returns:
        Dicionário de ambiente já isolado.
    """
    origem = os.environ if base is None else base
    return {chave: valor for chave, valor in origem.items() if chave in CHAVES_ENV_MCP}
