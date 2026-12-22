# TRACE: 008-alta-coesao-baixo-acoplamento | Bridge MCP → LangChain tools | sha256:1b9dcd45
"""Bridge MCP real via ``langchain-mcp-adapters``.

Conecta a servidores MCP (STDIO local, SSE remoto ou Streamable HTTP com OAuth),
lista as ferramentas expostas e as converte em tools LangChain vinculadas ao agente.
O gate de plano (``allow_external_mcp``) e checado antes de qualquer conexao.

Cada chamada abre e fecha a sessao MCP no proprio escopo (padrao seguro,
sem vazamento de conexao). Ferramentas sao nomeadas
``mcp_<servidor>__<ferramenta>`` para evitar colisao no ``bind_tools``.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager

from langchain_core.tools import StructuredTool
from mcp import ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

from permissoes.filtro_saida import validar_egress
from permissoes.mcp_stdio import env_mcp_isolado, validar_comando_stdio

logger = logging.getLogger(__name__)


class McpNaoPermitido(Exception):
    """O plano do tenant não permite MCP externo."""


class McpBloqueadoPolitica(Exception):
    """A Política de IA não autoriza este conector MCP."""


class FerramentaMcpNaoEncontrada(Exception):
    """A ferramenta não existe no servidor MCP."""


def checar_gate_plano(tenant_id: str) -> None:
    """Bloqueia a conexão se o plano do tenant explicitamente proibe MCP externo.

    Se o tenant nao possui TenantByokConfig, o acesso e permitido (default aberto).
    """
    from billing_byok.models import TenantByokConfig

    try:
        config = TenantByokConfig.objects.select_related("plan").get(tenant_id=tenant_id)
    except TenantByokConfig.DoesNotExist:
        logger.info("Tenant %s sem TenantByokConfig — permitindo MCP (default aberto).", tenant_id)
        return
    if not config.plan.allow_external_mcp:
        raise McpNaoPermitido("O plano do tenant não permite integração com MCP externo.")


def slugificar(nome: str) -> str:
    """Normaliza o nome do servidor para uso em nomes de ferramenta."""
    return re.sub(r"[^a-z0-9]+", "_", nome.lower()).strip("_") or "mcp"


def _parametros_stdio(connector) -> StdioServerParameters:
    """T133: valida o binário (allowlist) e isola o ambiente antes do spawn."""
    validar_comando_stdio(connector.command, connector.args or [])
    return StdioServerParameters(
        command=connector.command,
        args=connector.args or [],
        env=env_mcp_isolado(),
    )


def _montar_auth_headers(connector) -> dict[str, str]:
    """Monta headers de autenticacao para SSE e Streamable HTTP.

    Suporta:
    - OAuth via Vault (STREAMABLE_HTTP)
    - Headers customizados via user_config["custom_headers"] (SSE/HTTP)
    """
    from mcp_hub.services.credentials import credential_service

    headers = {}

    # Headers customizados do usuario (ex: x-client-id, x-client-secret)
    custom = getattr(connector, "user_config", {}) or {}
    if "custom_headers" in custom and isinstance(custom["custom_headers"], dict):
        headers.update(custom["custom_headers"])

    # OAuth para Streamable HTTP
    if connector.transport_type == "STREAMABLE_HTTP":
        headers.update(credential_service.obter_auth_headers(connector))

    return headers


@asynccontextmanager
async def _com_sessao(connector):
    """Abre uma sessao MCP inicializada (STDIO, SSE ou Streamable HTTP) como context manager."""
    if connector.transport_type == "SSE":
        validar_egress(connector.endpoint_url)
        headers = _montar_auth_headers(connector)
        async with sse_client(connector.endpoint_url, headers=headers or None, timeout=10) as (
            read,
            write,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    elif connector.transport_type == "STREAMABLE_HTTP":
        from mcp_hub.services.credentials import credential_service

        url = credential_service.resolver_endpoint_url(connector)
        validar_egress(url)
        headers = _montar_auth_headers(connector)
        async with streamablehttp_client(url, headers=headers, timeout=10) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    else:
        async with stdio_client(_parametros_stdio(connector)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def load_tools(session: ClientSession) -> list:
    """Carrega as tools do MCP via adaptador LangChain."""
    from langchain_mcp_adapters.tools import load_mcp_tools

    return await load_mcp_tools(session)


async def _listar_async(connector) -> list:
    async with _com_sessao(connector) as session:
        return await load_tools(session)


async def _executar_async(connector, nome_ferramenta: str, argumentos: dict) -> dict:
    async with _com_sessao(connector) as session:
        ferramentas = await load_tools(session)
        for ferramenta in ferramentas:
            if ferramenta.name == nome_ferramenta:
                return await ferramenta.ainvoke(argumentos)
    raise FerramentaMcpNaoEncontrada(f"Ferramenta {nome_ferramenta} não existe no servidor MCP.")


def listar_ferramentas(
    connector,
    *,
    tenant_id: str,
    politica_ia: dict | None = None,
    aplicar_politica: bool = True,
) -> list[dict]:
    """Lista as ferramentas expostas pelo servidor (para UI/teste de conexão).

    Por padrão a Política de IA é exigida (fail-closed). ``aplicar_politica=False``
    é reservado ao preview pré-publicação de um conector ainda não salvo, que
    continua sujeito ao gate de plano, à allowlist STDIO e ao ``validar_egress``.
    """
    checar_gate_plano(tenant_id)
    if aplicar_politica:
        politica = politica_ia if politica_ia is not None else _politica_do_tenant(tenant_id)
        autorizado, motivo = _autorizacao_mcp(politica, connector)
        if not autorizado:
            logger.warning(
                "Listagem MCP bloqueada pela Política de IA | %s | %s", connector.name, motivo
            )
            raise McpBloqueadoPolitica(f"MCP bloqueado pela Política de IA: {motivo}")
    try:
        ferramentas = asyncio.run(_listar_async(connector))
    except McpNaoPermitido:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha ao conectar em %s: %s", connector.name, exc)
        raise
    return [
        {
            "name": f.nome if hasattr(f, "nome") else f.name,
            "description": getattr(f, "description", "") or "",
        }
        for f in ferramentas
    ]


def _normalizar_resultado(resultado):
    """Extrai o texto/estrutura de um resultado MCP (lista de blocos de conteúdo)."""
    if isinstance(resultado, list):
        textos = [
            item.get("text")
            for item in resultado
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        if textos:
            return "\n".join(textos)
        for item in resultado:
            if isinstance(item, dict) and item.get("structuredContent"):
                return item["structuredContent"]
    return resultado


def _politica_do_tenant(tenant_id: str) -> dict:
    """Política ativa do tenant (fail-closed: ``{}`` quando não existe)."""
    from agente_runtime.grafo.politica_guardrails import carregar_politica_tenant

    return carregar_politica_tenant(tenant_id)


def _preset_e_categoria(conector) -> tuple[str, str | None]:
    """Preset de origem e categoria do conector (custom = ``("", "outros")``)."""
    preset = getattr(conector, "preset_origin", None)
    if preset is None:
        return "", "outros"
    return str(preset.pk), preset.categoria or "outros"


def _autorizacao_mcp(politica: dict, conector) -> tuple[bool, str]:
    """Autorização do conector pela seção MCP da política (fail-closed)."""
    from agente_runtime.grafo.politica_guardrails import verificar_mcp

    preset_id, categoria = _preset_e_categoria(conector)
    return verificar_mcp({"politica_ia": politica or {}}, preset_id, categoria)


def executar(
    connector,
    *,
    nome_ferramenta: str,
    argumentos: dict,
    tenant_id: str,
    politica_ia: dict | None = None,
) -> dict:
    """Executa uma ferramenta MCP de forma síncrona (abre e fecha a sessão).

    A política é relida na execução (defesa em profundidade): um vínculo
    antigo não sobrevive à mudança da política do tenant.
    """
    politica = politica_ia if politica_ia is not None else _politica_do_tenant(tenant_id)
    autorizado, motivo = _autorizacao_mcp(politica, connector)
    if not autorizado:
        logger.warning(
            "MCP bloqueado pela Política de IA | %s/%s | %s",
            connector.name,
            nome_ferramenta,
            motivo,
        )
        return {"erro": f"MCP bloqueado pela Política de IA: {motivo}"}

    checar_gate_plano(tenant_id)
    inicio = time.monotonic()
    try:
        resultado = asyncio.run(_executar_async(connector, nome_ferramenta, argumentos))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha na ferramenta MCP %s: %s", nome_ferramenta, exc)
        return {"erro": str(exc)}
    duracao_ms = int((time.monotonic() - inicio) * 1000)
    logger.info("MCP %s/%s executado em %sms", connector.name, nome_ferramenta, duracao_ms)
    return {"resultado": _normalizar_resultado(resultado)}


def testar_conexao(
    connector,
    *,
    tenant_id: str,
    politica_ia: dict | None = None,
    aplicar_politica: bool = True,
) -> dict:
    """Testa a conexão com um servidor MCP e retorna status + tools.

    Usado pelo endpoint AJAX de teste de conexão (T085/T086).
    """
    try:
        checar_gate_plano(tenant_id)
    except McpNaoPermitido as exc:
        return {"status": "bloqueado_plano", "erro": str(exc)}
    if aplicar_politica:
        politica = politica_ia if politica_ia is not None else _politica_do_tenant(tenant_id)
        autorizado, motivo = _autorizacao_mcp(politica, connector)
        if not autorizado:
            return {
                "status": "bloqueado_politica",
                "erro": f"MCP bloqueado pela Política de IA: {motivo}",
            }
    inicio = time.monotonic()
    try:
        ferramentas = asyncio.run(_listar_async(connector))
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        return {
            "status": "ok",
            "tools": [
                {
                    "name": f.nome if hasattr(f, "nome") else f.name,
                    "description": getattr(f, "description", "") or "",
                }
                for f in ferramentas
            ],
            "duracao_ms": duracao_ms,
        }
    except McpNaoPermitido as exc:
        return {"status": "bloqueado_plano", "erro": str(exc)}
    except Exception as exc:  # noqa: BLE001
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        logger.warning("Falha no teste de conexao MCP %s: %s", connector.name, exc)
        return {"status": "erro", "erro": str(exc), "duracao_ms": duracao_ms}


def tools_mcp_para_agente(
    agente, *, tenant_id: str, politica_ia: dict | None = None
) -> list[StructuredTool]:
    """Converte as ferramentas MCP vinculadas ao agente em tools LangChain.

    A política de IA é o mapa do que pode: entram só os conectores vinculados
    ao agente **e** liberados pela política ativa (preset/categoria). O gate
    de plano continua sendo o primeiro crivo; servidor não liberado é ignorado
    com log (não quebra a montagem). Cada tool sai com metadados de origem
    para o guardrail de execução não precisar adivinhar a origem pelo nome.
    """
    try:
        checar_gate_plano(tenant_id)
    except McpNaoPermitido:
        logger.info("MCP bloqueado pelo plano do tenant %s", tenant_id)
        return []

    politica = politica_ia if politica_ia is not None else _politica_do_tenant(tenant_id)

    tools: list[StructuredTool] = []
    for conector in agente.mcp_servers.filter(is_active=True):
        autorizado, motivo = _autorizacao_mcp(politica, conector)
        if not autorizado:
            logger.info("MCP '%s' inativo pela Política de IA: %s", conector.name, motivo)
            continue
        preset_id, categoria = _preset_e_categoria(conector)
        metadata = {
            "tool_category": "mcp",
            "tool_origin": "mcp",
            "mcp_preset_id": preset_id,
            "mcp_categoria": categoria,
        }
        prefixo = f"mcp_{slugificar(conector.name)}"
        try:
            ferramentas = asyncio.run(_listar_async(conector))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Servidor MCP %s indisponível: %s", conector.name, exc)
            continue
        for ferramenta in ferramentas:
            nome = f"{prefixo}__{ferramenta.name}"
            tools.append(
                StructuredTool.from_function(
                    func=lambda _c=conector, _n=ferramenta.name, _t=tenant_id, **kw: executar(
                        _c, nome_ferramenta=_n, argumentos=kw, tenant_id=_t
                    ),
                    name=nome,
                    description=(getattr(ferramenta, "description", "") or ""),
                    args_schema=getattr(ferramenta, "args_schema", None),
                    metadata=dict(metadata),
                )
            )
    return tools
