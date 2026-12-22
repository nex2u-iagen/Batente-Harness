# TRACE: 008-alta-coesao-baixo-acoplamento | Cliente MCP (STDIO/SSE/Streamable HTTP) | sha256:60ba00d8
"""Conector MCP compatível que delega ao bridge canônico.

Mantém o nome histórico ``ConectorMcp`` (e ``McpNaoPermitido``) para
chamadores antigos, mas não abre sessão própria: delega a
``ferramentas.bridge_mcp.listar_ferramentas``, que aplica plano, Política de
IA, allowlist STDIO e ``validar_egress`` antes de conectar.
"""

from __future__ import annotations

from ferramentas.bridge_mcp import McpNaoPermitido, listar_ferramentas


class ConectorMcp:
    """Compatibilidade: lista ferramentas pelo bridge MCP canônico."""

    def __init__(self, connector):
        self.connector = connector

    def listar_ferramentas(self, tenant_id):
        """Lista as ferramentas expostas pelo servidor MCP (via bridge canônico)."""
        return listar_ferramentas(self.connector, tenant_id=str(tenant_id))


__all__ = ["ConectorMcp", "McpNaoPermitido"]
