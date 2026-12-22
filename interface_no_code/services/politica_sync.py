# TRACE: 008-alta-coesao-baixo-acoplamento | Sincroniza atribuições feitas no painel com o rascunho da Política de IA. | sha256:8dbd0ff1
# TRACE: politica-ia | Sincronização painel→política: atualiza rascunho e marca pendência de publicação. | sha256:pendente
"""Sincroniza atribuições feitas no painel com o rascunho da Política de IA.

Quando o admin atribui MCPs, skills, plugins, A2A ou tools em seus fluxos
atuais (Governança, designer de agentes, MCP Hub, etc.), este service:

1. Obtém (ou cria) o rascunho do tenant — nunca a política ativa.
2. Faz *union* dos identificadores nos campos correspondentes do rascunho.
3. Marca ``pendente_publicacao=True`` e registra que é preciso salvar/publicar
   para que as alterações tenham validade.

A atribuição no painel continua sendo a fonte da ação do usuário; a política
é atualizada como reflexo no rascunho, preservando versionamento/publicação.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

from django.db import transaction

from interface_no_code.models import PoliticaIA
from interface_no_code.services.politica_ia import criar_rascunho

logger = logging.getLogger(__name__)


def _normalizar(valores: Iterable[str | None]) -> list[str]:
    vistos: set[str] = set()
    saida: list[str] = []
    for valor in valores:
        if valor is None:
            continue
        texto = str(valor).strip()
        if not texto or texto in vistos:
            continue
        vistos.add(texto)
        saida.append(texto)
    return saida


def _union_csv(atual: str, novos: Iterable[str | None]) -> tuple[str, bool]:
    existentes = _normalizar(atual.split(",") if atual else [])
    conjunto = set(existentes)
    alterou = False
    for item in _normalizar(novos):
        if item not in conjunto:
            existentes.append(item)
            conjunto.add(item)
            alterou = True
    return ",".join(existentes), alterou


def _dominio_de_endpoint(url: str) -> str | None:
    if not url:
        return None
    texto = str(url).strip()
    if "//" in texto:
        texto = texto.split("//", 1)[-1]
    texto = texto.split("/", 1)[0].strip().lower()
    if ":" in texto:
        texto = texto.split(":", 1)[0]
    return texto or None


def _categorias_de_presets(preset_ids: Iterable[str | None]) -> list[str]:
    """Categorias dos presets MCP informados (para manter o rascunho coerente)."""
    ids = _normalizar(preset_ids)
    if not ids:
        return []
    from mcp_hub.models import McpPreset

    return _normalizar(
        McpPreset.objects.filter(id__in=ids)
        .exclude(categoria="")
        .values_list("categoria", flat=True)
        .distinct()
    )


def _obter_rascunho(tenant) -> PoliticaIA:
    rascunho = PoliticaIA.objects.filter(tenant=tenant, ativo=False).order_by("-versao").first()
    if rascunho is None:
        rascunho = criar_rascunho(tenant.id)
    return rascunho


@transaction.atomic
def sincronizar_rascunho(
    tenant,
    *,
    mcp_preset_ids: Iterable[str | None] = (),
    mcp_habilitar: bool = False,
    mcp_customizados_habilitar: bool = False,
    skills_ids: Iterable[str | None] = (),
    skills_habilitar: bool = False,
    plugins_ids: Iterable[str | None] = (),
    plugins_habilitar: bool = False,
    a2a_endpoints: Iterable[str | None] = (),
    a2a_habilitar: bool = False,
    tools_nativas: Iterable[str | None] = (),
) -> tuple[PoliticaIA, bool]:
    """Aplica *union* dos componentes informados no rascunho do tenant.

    Retorna ``(rascunho, alterou)``. Quando ``alterou`` é True, o rascunho
    fica marcado como pendente de publicação.
    """
    if tenant is None:
        # Contexto sem tenant (plataforma): nada a sincronizar.
        # Retorna um placeholder não persistido para simplificar chamadores.
        return PoliticaIA(ativo=False), False

    rascunho = _obter_rascunho(tenant)
    alterou = False

    presets = _normalizar(mcp_preset_ids)
    if presets:
        novo, mudou = _union_csv(rascunho.mcp_presets_permitidos, presets)
        if mudou:
            rascunho.mcp_presets_permitidos = novo
            alterou = True
        categorias = _categorias_de_presets(presets)
        if categorias:
            novo_cat, mudou_cat = _union_csv(rascunho.mcp_categorias_permitidas, categorias)
            if mudou_cat:
                rascunho.mcp_categorias_permitidas = novo_cat
                alterou = True
    if mcp_habilitar and not rascunho.mcp_habilitado:
        rascunho.mcp_habilitado = True
        alterou = True
    if mcp_customizados_habilitar:
        if not rascunho.mcp_conectores_customizados_permitidos:
            rascunho.mcp_conectores_customizados_permitidos = True
            alterou = True
        novo_cat, mudou_cat = _union_csv(rascunho.mcp_categorias_permitidas, ["outros"])
        if mudou_cat:
            rascunho.mcp_categorias_permitidas = novo_cat
            alterou = True
        if not rascunho.mcp_habilitado:
            rascunho.mcp_habilitado = True
            alterou = True

    skills = _normalizar(skills_ids)
    if skills:
        novo, mudou = _union_csv(rascunho.skills_permitidas, skills)
        if mudou:
            rascunho.skills_permitidas = novo
            alterou = True
        if skills_habilitar and not rascunho.skill_habilitada:
            rascunho.skill_habilitada = True
            alterou = True

    plugins = _normalizar(plugins_ids)
    if plugins:
        novo, mudou = _union_csv(rascunho.plugins_permitidos, plugins)
        if mudou:
            rascunho.plugins_permitidos = novo
            alterou = True
        if plugins_habilitar and not rascunho.plugin_habilitado:
            rascunho.plugin_habilitado = True
            alterou = True

    dominios = _normalizar(_dominio_de_endpoint(e) for e in a2a_endpoints)
    if dominios:
        novo, mudou = _union_csv(rascunho.a2a_endpoints_permitidos, dominios)
        if mudou:
            rascunho.a2a_endpoints_permitidos = novo
            alterou = True
        if a2a_habilitar and not rascunho.a2a_habilitado:
            rascunho.a2a_habilitado = True
            alterou = True

    nativas = _normalizar(tools_nativas)
    if nativas:
        novo, mudou = _union_csv(rascunho.tools_nativas_permitidas, nativas)
        if mudou:
            rascunho.tools_nativas_permitidas = novo
            alterou = True

    if alterou:
        rascunho.pendente_publicacao = True
        rascunho.save()
        logger.info(
            "Política IA (rascunho v%s, tenant=%s) sincronizada pelo painel; pendente de publicação.",
            rascunho.versao,
            getattr(tenant, "id", tenant),
        )
    return rascunho, alterou


def presets_de_conectores(connector_ids: Iterable[str | None]) -> list[str]:
    """Resolve IDs de conectores MCP para IDs de preset (quando houver)."""
    ids = _normalizar(connector_ids)
    if not ids:
        return []
    from mcp_hub.models import McpServerConnector

    return [
        str(pid)
        for pid in McpServerConnector.objects.filter(pk__in=ids, preset_origin__isnull=False)
        .values_list("preset_origin_id", flat=True)
        .distinct()
        if pid
    ]


AVISO_PENDENTE_PUBLICACAO = (
    "Atribuições atualizadas no rascunho da Política de IA. "
    "Salve e publique a política para que tenham validade."
)
