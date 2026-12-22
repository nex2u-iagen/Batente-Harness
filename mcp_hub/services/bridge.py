# TRACE: 008-alta-coesao-baixo-acoplamento | Compatibilidade: reexporta o bridge MCP canônico. | sha256:38f81425
"""Compatibilidade: reexporta o bridge MCP canônico de ``ferramentas.bridge_mcp``.

Mantido como fachada sem lógica própria para que importações antigas de
``mcp_hub.services.bridge`` continuem funcionando sem criar um segundo
caminho de conexão com regras divergentes (política, egress, STDIO, plano).
O cliente MCP real vive em ``ferramentas.bridge_mcp``.
"""

from __future__ import annotations

from ferramentas.bridge_mcp import (
    FerramentaMcpNaoEncontrada,
    McpBloqueadoPolitica,
    McpNaoPermitido,
    _autorizacao_mcp,
    _com_sessao,
    _listar_async,
    _montar_auth_headers,
    _normalizar_resultado,
    _parametros_stdio,
    checar_gate_plano,
    executar,
    listar_ferramentas,
    load_tools,
    slugificar,
    testar_conexao,
    tools_mcp_para_agente,
)

__all__ = [
    "FerramentaMcpNaoEncontrada",
    "McpBloqueadoPolitica",
    "McpNaoPermitido",
    "_autorizacao_mcp",
    "_com_sessao",
    "_listar_async",
    "_montar_auth_headers",
    "_normalizar_resultado",
    "_parametros_stdio",
    "checar_gate_plano",
    "executar",
    "listar_ferramentas",
    "load_tools",
    "slugificar",
    "testar_conexao",
    "tools_mcp_para_agente",
]
