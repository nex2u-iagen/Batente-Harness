# TRACE: 008-alta-coesao-baixo-acoplamento | `montar_tools()` — junta ToolBus + REST + MCP + Plugins | sha256:31a96099
"""Montagem das ferramentas de um agente para o runtime.

Junta as ferramentas do ToolBus (allowlist imposta em codigo) com as
ferramentas MCP vinculadas ao agente (biblioteca da empresa), as
tools REST configuradas no tenant e as tools de plugins ativos.
Retorna a lista de tools LangChain usada no ``bind_tools`` e no ToolNode.

T131: builtin, REST e plugins usam a MESMA regra
``ferramenta_permitida(nome, allowlist)`` no bind; MCP fica no escopo do
servidor vinculado (M2M). O contexto recebido ``tool_allowlist`` para que
``ToolBus.executar`` re-check na execucao (defesa em profundidade).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ferramentas.toolbus import ToolBus

logger = logging.getLogger(__name__)


def montar_tools(agente, contexto: dict) -> list:
    """Monta as tools LangChain do agente para a sessao em execucao.

    Args:
        agente: instancia de ``agente_runtime.AgentTemplate``.
        contexto: dict com session, turn, tenant_id, department_id, employee_id.

    Returns:
        Lista de tools LangChain (ToolBus + REST + MCP + Plugins).
    """
    from ferramentas.bridge_mcp import tools_mcp_para_agente
    from ferramentas.rest_bridge import carregar_rest_tools
    from ferramentas.toolbus import ToolBus, ferramenta_permitida

    allowlist = agente.tool_allowlist or []
    # T131: allowlist no contexto => ToolBus.executar re-checa na execucao
    contexto = {**contexto, "tool_allowlist": allowlist}

    bus = ToolBus(contexto)
    tools = bus.tools_langchain(allowlist)

    # Tools REST do tenant — mesma regra da allowlist (T131)
    tenant_id = contexto.get("tenant_id")
    if tenant_id:
        try:
            rest_specs = carregar_rest_tools(tenant_id)
            for spec in rest_specs:
                if not ferramenta_permitida(spec.nome, allowlist):
                    continue
                tools.append(bus._como_tool(spec))
        except Exception as exc:
            logger.warning("Erro ao carregar REST tools: %s", exc)

    # Tools de plugins ativos — mesma regra da allowlist (T131)
    tools += _tools_de_plugins(agente, contexto, bus)

    # Tools MCP vinculadas ao agente (escopo por servidor M2M, nao por allowlist).
    # A política de IA é o mapa do que pode: só monta o MCP liberado por ela.
    tools += tools_mcp_para_agente(
        agente,
        tenant_id=tenant_id or "",
        politica_ia=contexto.get("politica_ia"),
    )

    logger.info("[tools] Agente '%s' | %d ferramentas carregadas", agente.name, len(tools))
    return tools


def _tools_de_plugins(agente, contexto: dict, bus: ToolBus) -> list:
    """Carrega tools dos plugins ativos vinculados ao agente.

    As specs vêm do catálogo único (``ferramentas.catalogo.specs_plugins``, T130);
    a allowlist usa a mesma regra unica das demais fontes (T131).
    """
    from ferramentas.catalogo import specs_plugins
    from ferramentas.toolbus import ferramenta_permitida

    specs = specs_plugins(agente, contexto)
    if not specs:
        return []

    allowlist = contexto.get("tool_allowlist")
    tools = []
    for spec in specs:
        if not ferramenta_permitida(spec.nome, allowlist):
            continue
        tools.append(bus._como_tool(spec))

    logger.info("Plugin tools carregadas: %d", len(tools))
    return tools
