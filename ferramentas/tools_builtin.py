# TRACE: 008-alta-coesao-baixo-acoplamento | 7 tools built-in (file, web, sql, viz, supervisão) | sha256:ff84fca6
"""Ferramentas built-in do ToolBus.

Cada função recebe os argumentos validados pelo schema Pydantic mais o
contexto de execução via ``ctx`` (dict com session, turn, tenant_id,
department_id, employee_id). O decorator ``@registrar_tool`` publica a
ferramenta no registro global do ToolBus.
"""

from __future__ import annotations

import logging

import httpx
from pydantic import BaseModel, Field

from ferramentas.toolbus import registrar_tool

logger = logging.getLogger(__name__)

_PREVIEW_LIMITE = 3000


# ---------------------------------------------------------------------------
# file_skill_office — escrita de arquivos na sandbox (leitura/escrita segura)
# ---------------------------------------------------------------------------


class FileSkillOfficeSchema(BaseModel):
    acao: str = Field(description="'criar' ou 'editar' o arquivo")
    caminho: str = Field(
        description="Caminho relativo dentro da sandbox (ex.: relatorios/vendas.txt)"
    )
    conteudo: str = Field(default="", description="Conteúdo do arquivo")


@registrar_tool(
    nome="file_skill_office",
    descricao="Cria ou edita arquivos (texto, planilha, documento) dentro da sandbox segura do tenant.",
    esquema=FileSkillOfficeSchema,
    categoria="builtin",
    requer_aprovacao=False,
)
def file_skill_office(
    acao: str, caminho: str, conteudo: str = "", ctx: dict | None = None
):
    from ferramentas.caminhos import CaminhoBloqueado, raiz_sandbox, resolver_caminho

    contexto = ctx or {}
    raiz = raiz_sandbox(
        contexto.get("tenant_id"), contexto.get("department_id")
    ).resolve()
    try:
        alvo = resolver_caminho(caminho, contexto)
    except CaminhoBloqueado as exc:
        return {"erro": str(exc)}
    if acao == "criar" and alvo.exists():
        return {"erro": "Arquivo já existe; use acao='editar'."}
    alvo.write_text(conteudo or "", encoding="utf-8")
    resultado = {
        "acao": acao,
        "caminho": str(alvo.relative_to(raiz)),
        "bytes": len(conteudo or ""),
    }
    try:
        from ferramentas.caminhos import _registrar_artefatos_sessao

        _registrar_artefatos_sessao(
            caminhos_resolvidos=[str(alvo)],
            ctx=contexto,
            tool_nome="file_skill_office",
            resultado=resultado,
        )
    except Exception:
        logger.exception("[file_skill_office] falha ao registrar artefato de sessão")
    return resultado


# ---------------------------------------------------------------------------
# web_skill — consulta HTTP respeitando a allowlist de egress
# ---------------------------------------------------------------------------


class WebSkillSchema(BaseModel):
    url: str = Field(
        description="URL pública a consultar (domínio na allowlist de egress)"
    )


@registrar_tool(
    nome="web_skill",
    descricao="Consulta páginas e APIs externas respeitando a allowlist de domínios do tenant.",
    esquema=WebSkillSchema,
    categoria="builtin",
    requer_aprovacao=False,
)
def web_skill(url: str, ctx: dict | None = None):
    from permissoes.filtro_saida import SaidaBloqueada, requisicao_egress

    session_id = (ctx or {}).get("session_id") or None
    try:
        resp = requisicao_egress(
            "GET",
            url,
            exigir_dominio=True,
            session_id=str(session_id) if session_id else None,
            timeout=15,
        )
        resp.raise_for_status()
    except SaidaBloqueada as exc:
        return {"erro": str(exc)}
    except httpx.HTTPError as exc:
        return {"erro": f"Falha ao consultar {url}: {exc}"}
    texto = resp.text[:_PREVIEW_LIMITE]
    return {"url": url, "status": resp.status_code, "preview": texto}


# ---------------------------------------------------------------------------
# comm_skill — comunicados/mensagens (ações mutáveis exigem aprovação)
# ---------------------------------------------------------------------------


class CommSkillSchema(BaseModel):
    destinatarios: list = Field(
        description="Lista de destinatários (e-mails ou cargos)"
    )
    assunto: str = Field(description="Assunto do comunicado")
    corpo: str = Field(description="Corpo do comunicado")


@registrar_tool(
    nome="comm_skill",
    descricao=(
        "STUB declarado (T138): prepara o rascunho de um comunicado para "
        "aprovação humana. NÃO envia — a plataforma ainda não possui canal "
        "de comunicação (e-mail/Slack/etc.)."
    ),
    esquema=CommSkillSchema,
    categoria="builtin",
    requer_aprovacao=True,
)
def comm_skill(destinatarios: list, assunto: str, corpo: str, ctx: dict | None = None):
    """Rascunho de comunicado — stub declarado (T138).

    Não existe canal de envio na plataforma: a tool apenas devolve o
    preview do comunicado e sinaliza explicitamente que nada foi enviado.
    O fluxo de aprovação (ação mutável) segue intacto.

    Args:
        destinatarios: Lista de destinatários (e-mails ou cargos).
        assunto: Assunto do comunicado.
        corpo: Corpo do comunicado.
        ctx: Contexto de execução da sessão (não utilizado pelo stub).

    Returns:
        Dict com o preview do comunicado, `enviado: False` e aviso do stub.
    """
    return {
        "destinatarios": destinatarios,
        "assunto": assunto,
        "corpo_preview": corpo[:500],
        "status": "stub_nao_implementado",
        "enviado": False,
        "requer_aprovacao": True,
        "aviso": (
            "comm_skill é um stub: nada foi enviado (canal de comunicação não implementado)."
        ),
    }


# ---------------------------------------------------------------------------
# analise_sql — consultas read-only no DuckDB (sandbox de dados)
# ---------------------------------------------------------------------------


class AnaliseSqlSchema(BaseModel):
    consulta: str = Field(
        description="SQL de leitura (SELECT/WITH/EXPLAIN/SHOW/DESCRIBE)"
    )
    limite: int = Field(
        default=100, ge=1, le=500, description="Máximo de linhas retornadas"
    )


@registrar_tool(
    nome="analise_sql",
    descricao="Executa consultas SQL somente leitura sobre as bases de dados do tenant (DuckDB).",
    esquema=AnaliseSqlSchema,
    categoria="dados",
    requer_aprovacao=False,
)
def analise_sql(consulta: str, limite: int = 100, ctx: dict | None = None):
    from ferramentas.duckdb_engine import (
        SqlSomenteLeitura,
        executar_sql,
        listar_tabelas,
    )

    tenant_id = str((ctx or {}).get("tenant_id") or "default")
    if consulta.strip().upper().startswith("SHOW TABLES"):
        return {"tabelas": listar_tabelas(tenant_id=tenant_id)}
    try:
        return executar_sql(consulta, limite=limite, tenant_id=tenant_id)
    except SqlSomenteLeitura as exc:
        return {"erro": str(exc)}


# ---------------------------------------------------------------------------
# gerar_visualizacao — gráficos SVG autocontidos (gráficos são tools)
# ---------------------------------------------------------------------------


class GerarVisualizacaoSchema(BaseModel):
    dados: list[dict] = Field(
        description="Linhas de dados (ex.: [{'mes': 'jan', 'total': 10}])"
    )
    tipo: str = Field(default="barra", pattern="^(barra|linha|pizza)$")
    titulo: str = Field(default="", description="Título do gráfico")
    coluna_rotulo: str = Field(
        default="", description="Nome da coluna usada como rótulo"
    )
    coluna_valor: str = Field(default="", description="Nome da coluna usada como valor")


@registrar_tool(
    nome="gerar_visualizacao",
    descricao="Gera um gráfico (barra, linha ou pizza) em HTML/SVG a partir de dados tabulares.",
    esquema=GerarVisualizacaoSchema,
    categoria="dados",
    requer_aprovacao=False,
)
def gerar_visualizacao(
    dados: list[dict],
    tipo: str = "barra",
    titulo: str = "",
    coluna_rotulo: str = "",
    coluna_valor: str = "",
    ctx: dict | None = None,
):
    from ferramentas.visualizacao import gerar_html, normalizar_dados

    norm = (
        dados
        if dados and "_rotulo" in dados[0]
        else normalizar_dados(dados, coluna_rotulo or None, coluna_valor)
    )
    if not norm:
        return {"erro": "Sem dados suficientes para gerar o gráfico."}
    return {
        "html": gerar_html(norm, tipo=tipo, titulo=titulo),
        "registros": len(norm),
    }


# ---------------------------------------------------------------------------
# supervisao_departamento — métricas para o agente supervisor
# ---------------------------------------------------------------------------


class SupervisaoSchema(BaseModel):
    metrica: str = Field(description="Métrica: sessoes, custos, aprovacoes ou agentes")


@registrar_tool(
    nome="supervisao_departamento",
    descricao="Consulta métricas operacionais do departamento (sessões, custos, aprovações, agentes).",
    esquema=SupervisaoSchema,
    categoria="supervisao",
    requer_aprovacao=False,
)
def supervisao_departamento(metrica: str, ctx: dict | None = None):
    department_id = ctx.get("department_id")
    if not department_id:
        return {
            "erro": "Contexto sem departamento; métricas de supervisão indisponíveis."
        }
    from ferramentas.supervisao import consultar

    return consultar(department_id=department_id, metrica=metrica.lower())


def _preview_builtin() -> None:
    """Gatilho de importação para garantir registro das ferramentas."""
    return


# Auto-registra ferramentas determinísticas
import ferramentas.tools_deterministicas  # noqa: F401
