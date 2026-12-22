# TRACE: 008-alta-coesao-baixo-acoplamento | Conector MCP: integra o barramento de ferramentas a servidores MCP. | sha256:5791b107
"""Conector MCP: fachada fina sobre o cliente canônico ``ferramentas.bridge_mcp``.

Antes havia uma segunda implementação completa de sessão MCP aqui (sem
política de IA e sem ``validar_egress``). Agora toda conexão passa pelo
bridge canônico, com as mesmas regras de plano, Política de IA, allowlist
STDIO e filtro de egress.
"""

from __future__ import annotations

from ferramentas.bridge_mcp import McpNaoPermitido
from ferramentas.mcp import ConectorMcp

__all__ = ["ConectorMcp", "McpNaoPermitido"]
