# TRACE: 008-alta-coesao-baixo-acoplamento | TDD: a Política de IA é o mapa de autorização dos MCPs. | sha256:df880010
# TRACE: politica-ia | TDD: a política é o mapa de autorização dos MCPs (fail-closed) | sha256:pendente
"""TDD: a Política de IA é o mapa de autorização dos MCPs.

Um MCP chega ao tenant (biblioteca da empresa) e pode até ser vinculado a um
agente, mas só fica **ativo** quando a política libera explicitamente o
preset/categoria. A execução despacha cada tool pela origem: MCP pela seção
MCP da política, as demais pela regra de tools. Sem política, sem metadados
de origem, com listas vazias, com preset proibido ou com conector customizado
sem opt-in, a execução é negada — nunca liberada por omissão.
"""

from __future__ import annotations

from agente_runtime.grafo.politica_guardrails import (
    verificar_autorizacao_tool,
    verificar_mcp,
)


def _estado(**politica) -> dict:
    """Estado do grafo com a política informada (o resto vem do fail-closed)."""
    base = {
        "mcp_habilitado": True,
        "mcp_conectores_customizados_permitidos": False,
        "mcp_presets_permitidos": [],
        "mcp_presets_proibidos": [],
        "mcp_categorias_permitidas": [],
        "categorias_tools_permitidas": [],
        "tools_proibidas": [],
        "tools_nativas_permitidas": [],
    }
    base.update(politica)
    return {"politica_ia": base}


def _meta(preset: str = "github-mcp", categoria: str | None = "code") -> dict:
    return {"tool_origin": "mcp", "mcp_preset_id": preset, "mcp_categoria": categoria}


def test_mcp_liberado_por_preset_e_categoria_executa():
    estado = _estado(
        mcp_presets_permitidos=["github-mcp"],
        mcp_categorias_permitidas=["code"],
    )

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is True, motivo


def test_mcp_sem_politica_ativa_nao_executa():
    """Fail-closed: nenhuma política ativa ⇒ nenhum MCP ativo."""
    ok, motivo = verificar_autorizacao_tool({}, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "não estão habilitadas" in motivo


def test_mcp_desabilitado_na_politica_nao_executa():
    estado = _estado(mcp_habilitado=False)

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "não estão habilitadas" in motivo


def test_mcp_preset_proibido_prevalece_sobre_lista_permitida():
    estado = _estado(
        mcp_presets_permitidos=["github-mcp"],
        mcp_presets_proibidos=["github-mcp"],
        mcp_categorias_permitidas=["code"],
    )

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "proibidos" in motivo


def test_mcp_preset_fora_da_lista_permitida_nao_executa():
    estado = _estado(
        mcp_presets_permitidos=["slack-mcp"],
        mcp_categorias_permitidas=["code"],
    )

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "autorizados" in motivo


def test_mcp_categoria_fora_da_politica_nao_executa():
    estado = _estado(
        mcp_presets_permitidos=["github-mcp"],
        mcp_categorias_permitidas=["email"],
    )

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "Categoria MCP" in motivo


def test_mcp_com_listas_vazias_e_bloqueado_fail_closed():
    """Listas vazias não são "sem restrição": bloqueiam tudo."""
    estado = _estado()

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "fail-closed" in motivo


def test_mcp_com_categorias_vazias_e_bloqueado_fail_closed():
    estado = _estado(mcp_presets_permitidos=["github-mcp"])

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "categoria MCP" in motivo


def test_mcp_com_presets_permitidos_vazios_bloqueia_preset():
    estado = _estado(mcp_categorias_permitidas=["code"])

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_github__listar_prs", _meta())

    assert ok is False
    assert "preset" in motivo.lower()


def test_mcp_sem_metadados_de_origem_falha_fechado():
    """Tool chamada ``mcp_*`` sem metadata não herda a liberação global."""
    estado = _estado()  # só o interruptor global ligado

    ok, motivo = verificar_autorizacao_tool(estado, "mcp_forjada__tool", None)

    assert ok is False
    assert "metadados de origem" in motivo


def test_conector_sem_preset_bloqueado_sem_opt_in_de_customizados():
    """Conector sem preset de origem exige opt-in explícito na política."""
    estado = _estado(
        mcp_presets_permitidos=["github-mcp"],
        mcp_categorias_permitidas=["code"],
    )

    ok, motivo = verificar_autorizacao_tool(
        estado, "mcp_custom__tool", _meta(preset="", categoria=None)
    )

    assert ok is False
    assert "sem preset" in motivo


def test_conector_customizado_liberado_com_opt_in_e_categoria_outros():
    estado = _estado(
        mcp_conectores_customizados_permitidos=True,
        mcp_categorias_permitidas=["outros"],
    )

    ok, motivo = verificar_autorizacao_tool(
        estado, "mcp_custom__tool", _meta(preset="", categoria="outros")
    )

    assert ok is True, motivo


def test_conector_customizado_exige_categoria_outros():
    estado = _estado(
        mcp_conectores_customizados_permitidos=True,
        mcp_categorias_permitidas=["code"],
    )

    ok, motivo = verificar_autorizacao_tool(
        estado, "mcp_custom__tool", _meta(preset="", categoria="outros")
    )

    assert ok is False
    assert "Categoria MCP" in motivo


def test_conector_customizado_nao_herda_categoria_privilegiada():
    """Mesmo com flag ligado, custom só entra pela categoria canônica ``outros``."""
    estado = _estado(
        mcp_conectores_customizados_permitidos=True,
        mcp_categorias_permitidas=["financeiro"],
    )

    ok, motivo = verificar_autorizacao_tool(
        estado, "mcp_custom__tool", _meta(preset="", categoria="financeiro")
    )

    assert ok is False
    assert "outros" in motivo


def test_verificar_mcp_exige_categoria_declarada_para_preset():
    estado = _estado(
        mcp_presets_permitidos=["github-mcp"],
        mcp_categorias_permitidas=["code"],
    )

    ok, motivo = verificar_mcp(estado, "github-mcp", None)

    assert ok is False
    assert "categoria" in motivo.lower()


def test_tool_nao_mcp_continua_na_regra_de_tools():
    """Dispatch não afrouxa as tools comuns: categoria declarada continua valendo."""
    estado = _estado(categorias_tools_permitidas=["leitura"])

    ok, motivo = verificar_autorizacao_tool(estado, "ler_arquivo", {"tool_category": "leitura"})
    assert ok is True, motivo

    ok, motivo = verificar_autorizacao_tool(
        estado, "escrever_arquivo", {"tool_category": "escrita"}
    )
    assert ok is False
    assert "não está autorizada" in motivo
