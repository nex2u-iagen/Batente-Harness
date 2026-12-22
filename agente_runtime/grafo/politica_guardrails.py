# TRACE: 008-alta-coesao-baixo-acoplamento | Guardrails da Política de IA aplicados em tempo real no ciclo ReAct. | sha256:8ba2a3c6
# TRACE: politica-ia | Guardrails da Política de IA no grau do agente | sha256:pendente
"""Guardrails da Política de IA aplicados em tempo real no ciclo ReAct.

Cada função recebe o ``estado`` do grafo (que deve conter ``politica_ia``
inyectada no ``state_data``) e devolve ``(ok, motivo)``. Quando ``ok`` é
``False``, o nó chamador deve bloquear a execução (fail-closed).

Princípio: se não houver política ativa para o tenant, tudo é bloqueado
(fail-closed).
"""

from __future__ import annotations

import logging
import re

from interface_no_code.models import PoliticaIA

logger = logging.getLogger(__name__)


def _nome_dependencia(dependencia: str) -> str:
    """Nome base de uma dependência: ``'pandas>=2.0'`` → ``'pandas'``."""
    return re.split(r"[\[\]>=~!@;,<]", dependencia, maxsplit=1)[0].strip()


def carregar_politica_tenant(tenant_id) -> dict:
    """Carrega a política ativa do tenant para injeção no state_data.

    Retorna dicionário vazio (fail-closed) se não houver política ativa.
    """
    try:
        politica = PoliticaIA.objects.get(tenant_id=tenant_id, ativo=True)
        return politica.to_dict()
    except PoliticaIA.DoesNotExist:
        logger.debug("Nenhuma Política de IA ativa para o tenant %s — fail-closed", tenant_id)
        return {}


def verificar_provedor_llm(estado: dict, provedor: str) -> tuple[bool, str]:
    """Verifica se o provedor de LLM está na whitelist da política."""
    politica = estado.get("politica_ia") or {}
    permitidos = politica.get("provedores_permitidos", [])
    if not permitidos:
        return False, "Nenhum provedor LLM autorizado pela política (fail-closed)."
    if provedor not in permitidos:
        return False, f"Provedor '{provedor}' não está na lista autorizada pela política."
    return True, ""


def verificar_tool(estado: dict, nome_tool: str, categoria: str | None = None) -> tuple[bool, str]:
    """Verifica se uma tool está autorizada pela política.

    Regras (fail-closed):
    - Se a política não tem categorias definidas → bloqueado.
    - Se a tool está na lista nominal proibida → bloqueado (prevalece).
    - Se a tool é nativa e está na lista de tools nativas permitidas → liberado.
    - Se categoria informada e não está nas permitidas → bloqueado.
    """
    politica = estado.get("politica_ia") or {}
    categorias = politica.get("categorias_tools_permitidas", [])
    proibidas = politica.get("tools_proibidas", [])
    nativas_permitidas = politica.get("tools_nativas_permitidas", [])

    if not categorias and not nativas_permitidas:
        return False, "Nenhuma categoria de tool autorizada pela política (fail-closed)."

    if proibidas and nome_tool in proibidas:
        return False, f"Tool '{nome_tool}' está na lista de tools proibidas pela política."

    # Tool nativa explicitamente permitida na política prevalece sobre categoria.
    if nativas_permitidas and nome_tool in nativas_permitidas:
        return True, ""

    # Fail-closed: sem categoria declarada não há como provar que a tool está
    # autorizada. Antes, `categoria is None` caía no `return True` final e uma
    # tool sem categoria (ex.: wrapper sem o atributo) furava a política.
    if not categoria:
        return False, f"Tool '{nome_tool}' sem categoria declarada (fail-closed)."

    if categoria not in categorias:
        return False, f"Categoria '{categoria}' não está autorizada pela política."

    return True, ""


def verificar_a2a(estado: dict, endpoint_url: str, auth_type: str = "none") -> tuple[bool, str]:
    """Verifica se uma conexão A2A é permitida pela política."""
    politica = estado.get("politica_ia") or {}

    if not politica.get("a2a_habilitado"):
        return False, "A2A não está habilitado pela política do tenant."

    if politica.get("a2a_autenticacao_obrigatoria") and auth_type == "none":
        return False, "A2A exige autenticação (auth_type='none' bloqueado pela política)."

    endpoints = politica.get("a2a_endpoints_permitidos", [])
    if not endpoints:
        # Fail-closed: A2A habilitado sem domínios explícitos não delega para
        # lugar nenhum (menor privilégio — nada liberado por omissão).
        return False, "Nenhum domínio A2A autorizado pela política (fail-closed)."
    # Verifica se o endpoint corresponde a algum domínio permitido
    # (compara só o host — porta não é critério de política).
    dominio = (
        endpoint_url.split("//")[-1].split("/")[0].lower()
        if "//" in endpoint_url
        else endpoint_url.lower()
    )
    dominio = dominio.split(":")[0]
    if dominio not in [e.lower().split(":")[0] for e in endpoints]:
        return False, f"Endpoint A2A '{endpoint_url}' não está na lista de domínios permitidos."

    return True, ""


def verificar_plugin(
    estado: dict, classificacao_seguranca: str, permissoes_exigidas: list[str], tem_checksum: bool
) -> tuple[bool, str]:
    """Verifica se um plugin pode ser ativado/executado pela política."""
    politica = estado.get("politica_ia") or {}

    if not politica.get("plugin_habilitado"):
        return False, "Plugins não estão habilitados pela política do tenant."

    ordem = ["baixo", "medio", "alto", "critico"]
    classificacao = str(classificacao_seguranca or "").lower()
    maxima = str(politica.get("plugin_classificacao_maxima", "baixo") or "baixo").lower()

    # Fail-closed: classificação desconhecida não entra no `index()` (que
    # estourava ValueError e derrubava a view) e é bloqueada; política com
    # máximo inválido cai para o menor privilégio.
    if classificacao not in ordem:
        return (
            False,
            f"Classificação de plugin desconhecida ('{classificacao_seguranca}'): bloqueada (fail-closed).",
        )
    if maxima not in ordem:
        maxima = "baixo"

    if ordem.index(classificacao) > ordem.index(maxima):
        return (
            False,
            f"Plugin com classificação '{classificacao_seguranca}' acima do máximo permitido '{maxima}'.",
        )

    if politica.get("plugin_checksum_obrigatorio") and not tem_checksum:
        return False, "Checksum SHA-256 obrigatório e não foi fornecido para o plugin."

    permitidas = politica.get("plugin_permissoes_permitidas", [])
    for perm in permissoes_exigidas:
        if perm not in permitidas:
            return False, f"Permissão '{perm}' não está autorizada pela política de plugins."

    return True, ""


def _contem_padrao_perigoso(skill_markdown: str) -> str | None:
    """Retorna o primeiro padrão perigoso encontrado no SKILL.md, ou None."""
    markdown_lower = skill_markdown.lower()
    for padrao in ("os.system", "subprocess", "eval(", "exec(", "__import__"):
        if padrao in markdown_lower:
            return padrao
    return None


def verificar_skill(
    estado: dict, skill_markdown: str, dependencias: list[str], is_system: bool
) -> tuple[bool, str]:
    """Verifica se uma skill pode ser criada/executada pela política."""
    politica = estado.get("politica_ia") or {}

    if not politica.get("skill_habilitada"):
        return False, "Skills customizadas não estão habilitadas pela política do tenant."

    if politica.get("skill_apenas_sistema_sensivel") and not is_system:
        # Skills do tenant não podem declarar recursos sensíveis: o scan de
        # padrões perigosos vale mesmo sem skill_scan_estatico_obrigatorio.
        padrao = _contem_padrao_perigoso(skill_markdown)
        if padrao:
            return (
                False,
                f"Skill de tenant contém recurso sensível ('{padrao}') e a política "
                "reserva esses recursos a skills do sistema.",
            )

    if politica.get("skill_scan_estatico_obrigatorio"):
        padrao = _contem_padrao_perigoso(skill_markdown)
        if padrao:
            return False, f"SKILL.md contém padrão perigo: '{padrao}'."

    aprovadas = politica.get("skill_dependencias_aprovadas", [])
    for dep in dependencias:
        # Fail-closed: lista aprovada vazia não aprova nada; compara o nome
        # base ('pandas>=2.0' → 'pandas') para não bloquear por versão.
        if _nome_dependencia(dep).lower() not in aprovadas:
            return False, f"Dependência '{dep}' não está na lista aprovada pela política de skills."

    return True, ""


def verificar_dados_sensiveis(
    estado: dict, contem_dados_sensiveis: bool, provedor_externo: bool
) -> tuple[bool, str]:
    """Verifica se o envio de dados sensíveis para provedor externo é permitido.

    Regras:
    - Se há dados sensíveis E provedor externo E anonimização não obrigatória:
      permitido (os dados devem ser anonimizados antes do envio pelo pipeline).
    - Se há dados sensíveis E provedor externo E anonimização obrigatória:
      bloqueado (fail-closed — o pipeline deve anonimizar ou não enviar).
    - Se não há política ativa: fail-closed.
    """
    politica = estado.get("politica_ia") or {}

    if contem_dados_sensiveis and provedor_externo:
        if not politica.get("dados_sensiveis_externo_permitido"):
            return (
                False,
                "Envio de dados sensíveis para provedor externo não está permitido pela política.",
            )
        if politica.get("anonimizacao_obrigatoria"):
            return (
                False,
                "Anonimização obrigatória: dados sensíveis não podem sair para provedor externo sem máscara.",
            )

    return True, ""


def verificar_rede_externa(estado: dict) -> tuple[bool, str]:
    """Verifica se o agente pode fazer chamadas de rede externa."""
    politica = estado.get("politica_ia") or {}
    if not politica.get("rede_externa_permitida"):
        return False, "Rede externa não está permitida pela política do tenant."
    return True, ""


def verificar_mcp(estado: dict, preset_id: str, categoria: str | None = None) -> tuple[bool, str]:
    """Verifica se uma conexão MCP é permitida pela política do tenant.

    Regras (fail-closed — listas vazias bloqueiam tudo):
    - Se ``mcp_habilitado`` for False → bloqueado.
    - Se o preset estiver na lista de proibidos → bloqueado (prevalece).
    - Se ``mcp_categorias_permitidas`` estiver vazia → bloqueado.
    - Sem preset de origem (conector customizado) → exige explicitamente
      ``mcp_conectores_customizados_permitidos``; a categoria é sempre ``outros``.
    - Com preset de origem, ``mcp_presets_permitidos`` vazia → bloqueado; preset
      fora da lista → bloqueado.
    - Categoria ausente ou fora das categorias permitidas → bloqueado.
    """
    politica = estado.get("politica_ia") or {}

    if not politica.get("mcp_habilitado"):
        return False, "Conexões MCP não estão habilitadas pela política do tenant."

    proibidos = politica.get("mcp_presets_proibidos", [])
    if preset_id and proibidos and preset_id in proibidos:
        return False, f"MCP '{preset_id}' está na lista de presets proibidos pela política."

    categorias = politica.get("mcp_categorias_permitidas", [])
    if not categorias:
        return False, "Nenhuma categoria MCP autorizada pela política (fail-closed)."

    if preset_id:
        permitidos = politica.get("mcp_presets_permitidos", [])
        if not permitidos:
            return False, "Nenhum preset MCP autorizado pela política (fail-closed)."
        if preset_id not in permitidos:
            return (
                False,
                f"MCP '{preset_id}' não está na lista de presets autorizados pela política.",
            )
        if not categoria:
            return False, "Conector MCP sem categoria declarada (fail-closed)."
        categoria_efetiva = categoria
    else:
        if not politica.get("mcp_conectores_customizados_permitidos"):
            return (
                False,
                "Conector MCP sem preset de origem não está autorizado pela política "
                "(habilite conectores customizados na Política de IA).",
            )
        # Conector sem preset não tem categoria de catálogo: a categoria canônica
        # é sempre ``outros`` (nunca herda uma categoria mais privilegiada).
        categoria_efetiva = "outros"

    if categoria_efetiva not in categorias:
        return False, f"Categoria MCP '{categoria_efetiva}' não está autorizada pela política."

    return True, ""


def verificar_autorizacao_tool(
    estado: dict, nome_tool: str, metadata: dict | None = None
) -> tuple[bool, str]:
    """Despacha a autorização de execução pela origem declarada da tool.

    A política é um mapa: cada origem é autorizada pela sua própria seção.
    - Tool MCP (prefixo ``mcp_``/``mcp.``) → seção MCP (preset + categoria).
      Sem metadados de origem falha fechado: uma tool forjada com nome
      ``mcp_*`` não herda a liberação do interruptor global.
    - Demais tools → regra nominal/categoria (``verificar_tool``).
    """
    metadata = metadata or {}
    if nome_tool.startswith(("mcp_", "mcp.")):
        if metadata.get("tool_origin") != "mcp":
            return False, f"Tool '{nome_tool}' MCP sem metadados de origem (fail-closed)."
        return verificar_mcp(
            estado,
            str(metadata.get("mcp_preset_id") or ""),
            metadata.get("mcp_categoria") or None,
        )
    return verificar_tool(estado, nome_tool, metadata.get("tool_category"))


def verificar_tool_os_arquivo(estado: dict, nome_tool: str) -> tuple[bool, str]:
    """Verifica se uma tool de sistema de arquivos (categoria os_arquivo) é permitida.

    Regras (fail-closed):
    - Sem política ativa → bloqueado.
    - Política sem categoria `sistema_arquivos` → bloqueado.
    - Tool na lista `tools_proibidas` → bloqueado (prevalece).
    """
    politica = estado.get("politica_ia") or {}
    categorias = politica.get("categorias_tools_permitidas", [])
    proibidas = politica.get("tools_proibidas", [])

    if not categorias:
        return False, "Nenhuma categoria de tool autorizada pela política (fail-closed)."

    if proibidas and nome_tool in proibidas:
        return False, f"Tool '{nome_tool}' está na lista de tools proibidas pela política."

    if "sistema_arquivos" not in categorias:
        return False, "Categoria 'sistema_arquivos' não está autorizada pela política do tenant."

    return True, ""


def aplicar_guardrails_llm(estado: dict, provedor: str) -> tuple[bool, str]:
    """Aplica todos os guardrails relevantes antes de uma chamada LLM."""
    return verificar_provedor_llm(estado, provedor)


def aplicar_guardrails_tool(
    estado: dict, nome_tool: str, categoria: str | None = None
) -> tuple[bool, str]:
    """Aplica todos os guardrails relevantes antes de executar uma tool.

    Estende `verificar_tool` com suporte a tools de sistema de arquivos
    (categoria `os_arquivo.*`), integradas à política de IA fail-closed.
    """
    # Tools de sistema de arquivos têm categoria dedicada
    if nome_tool.startswith("os_arquivo.") or nome_tool in (
        "listar_diretorio",
        "info_arquivo",
        "ler_texto",
        "calcular_hash",
        "encontrar_duplicatas",
        "criar_pasta",
        "escrever_arquivo",
        "editar_arquivo",
        "copiar_arquivo",
        "mover_arquivo",
        "renomear_arquivo",
        "excluir_arquivo",
        "excluir_pasta_vazia",
        "restaurar_da_quarentena",
        "organizar_por_extensao",
        "limpar_temporarios",
    ):
        return verificar_tool_os_arquivo(estado, nome_tool)
    return verificar_tool(estado, nome_tool, categoria)
