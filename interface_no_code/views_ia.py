# TRACE: 008-alta-coesao-baixo-acoplamento | Views do fluxo guiado de criação/revisão da Política de IA. | sha256:fd307961
# TRACE: politica-ia | Views do canvas único de Política de IA por tenant | sha256:pendente
"""Views do canvas único da Política de IA.

A política é editada em uma sola página com navegação por seções e
pré-visualização do documento gerado. O rascunho é persistido como
PoliticaIA com ativo=False até a publicação final. O antigo fluxo de 10
etapas redireciona para este canvas (compatibilidade).
"""

from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View

from ferramentas.toolbus import listar_ferramentas
from interface_no_code.models import AtivacaoTrilhaEtapa, PoliticaIA
from interface_no_code.permissoes_ui import requerir_supervisor, tenant_do
from interface_no_code.services.ativacao import definir_status_etapa, resumo_trilha
from interface_no_code.services.politica_ia import (
    CATEGORIAS_MCP_VALIDAS,
    CATEGORIAS_TOOLS_VALIDAS,
    PERMISSOES_PLUGIN_VALIDAS,
    PROVEDORES_VALIDOS,
    criar_rascunho,
    gerar_minuta,
    publicar,
    secoes_obrigatorias_preenchidas,
    validar_categorias_mcp,
    validar_categorias_tools,
    validar_mcp_presets,
    validar_permissoes_plugin,
    validar_provedores,
    validar_tools_nativas,
)
from mcp_hub.models import McpPreset

# Seções do canvas, em ordem de leitura (slug, título).
SECOES: list[tuple[str, str]] = [
    ("conformidade", "Conformidade e propósito"),
    ("provedores", "Provedores de LLM"),
    ("tools", "Ferramentas e capacidades"),
    ("mcp", "Conectores MCP"),
    ("isolamento", "Isolamento e execução"),
    ("a2a", "Conexões entre agentes (A2A)"),
    ("plugins", "Plugins"),
    ("skills", "Skills"),
    ("autonomia", "Autonomia e aprovação"),
    ("lgpd", "Dados e privacidade (LGPD)"),
    ("publicacao", "Revisão e publicação"),
]

# Rótulos em linguagem simples para as permissões de plugin (leigos).
PERMISSOES_PLUGIN_LABELS = {
    "sandbox:execute": "Executar código em ambiente isolado",
    "network:egress": "Acessar a internet",
    "fs:write": "Escrever arquivos",
}


def _resumos(p: PoliticaIA) -> dict[str, str]:
    """Resumo curto do estado de cada seção (exibido na navegação)."""
    provedores = p.provedores_lista
    categorias = p.categorias_tools_lista
    return {
        "conformidade": (
            f"{p.get_nivel_risco_pl2338_display()} · revisão a cada {p.revisao_periodica_dias} dias"
        ),
        "provedores": (
            f"{len(provedores)} autorizado(s)" if provedores else "Nenhum — tudo bloqueado"
        ),
        "tools": f"{len(categorias)} categoria(s)" if categorias else "Nenhuma — bloqueada",
        "isolamento": (
            "Rede externa liberada" if p.rede_externa_permitida else "Rede externa bloqueada"
        ),
        "a2a": "Ligado" if p.a2a_habilitado else "Desligado",
        "plugins": "Ligados" if p.plugin_habilitado else "Desligados",
        "mcp": "Ligado" if p.mcp_habilitado else "Desligado",
        "skills": "Ligadas" if p.skill_habilitada else "Desligadas",
        "autonomia": p.get_autonomia_nivel_display(),
        "lgpd": (
            f"Retenção {p.retencao_dias} dias · anonimização "
            f"{'ativa' if p.anonimizacao_obrigatoria else 'inativa'}"
        ),
        "publicacao": "Revise o documento e publique",
    }


def _rascunho_para_edicao(tenant) -> PoliticaIA:
    """Rascunho existente ou instância nova **não persistida**.

    O GET do canvas nunca cria linha em branco no histórico (uma visita
    ociosa não deve poluir "Histórico de versões").
    """
    rascunho = PoliticaIA.objects.filter(tenant=tenant, ativo=False).order_by("-versao").first()
    if rascunho is None:
        ultima = PoliticaIA.objects.filter(tenant=tenant).order_by("-versao").first()
        proxima = (ultima.versao + 1) if ultima else 1
        rascunho = PoliticaIA(tenant=tenant, versao=proxima, ativo=False)
    return rascunho


def _obter_ou_criar_rascunho(request, tenant) -> PoliticaIA:
    """Obtém o rascunho mais recente (ativo=False) ou cria um novo (POST)."""
    rascunho = PoliticaIA.objects.filter(tenant=tenant, ativo=False).order_by("-versao").first()
    if rascunho is None:
        rascunho = criar_rascunho(tenant.id, usuario=request.user)
    return rascunho


def _aplicar_secao(rascunho: PoliticaIA, secao: str, dados) -> None:
    """Aplica os campos de uma seção do canvas no rascunho (in-place).

    A validação roda **antes** da atribuição: quando levanta ValueError,
    nenhum campo da seção é alterado e o restante do canvas continua válido.
    """
    if secao == "conformidade":
        rascunho.nivel_risco_pl2338 = dados.get("nivel_risco_pl2338", rascunho.nivel_risco_pl2338)
        rascunho.iso_42001_alinhado = "iso_42001_alinhado" in dados
        rascunho.auditoria_obrigatoria = "auditoria_obrigatoria" in dados
        try:
            rascunho.revisao_periodica_dias = int(dados.get("revisao_periodica_dias", 90))
        except (TypeError, ValueError):
            rascunho.revisao_periodica_dias = 90

    elif secao == "provedores":
        provedores = dados.getlist("provedores_permitidos")
        rascunho.provedores_permitidos = ",".join(validar_provedores(provedores))

    elif secao == "tools":
        categorias = dados.getlist("categorias_tools_permitidas")
        rascunho.categorias_tools_permitidas = ",".join(validar_categorias_tools(categorias))
        rascunho.tools_proibidas = dados.get("tools_proibidas", rascunho.tools_proibidas)
        ferramentas_nativas = dados.getlist("tools_nativas_permitidas")
        rascunho.tools_nativas_permitidas = ",".join(validar_tools_nativas(ferramentas_nativas))

    elif secao == "mcp":
        rascunho.mcp_habilitado = "mcp_habilitado" in dados
        rascunho.mcp_conectores_customizados_permitidos = (
            "mcp_conectores_customizados_permitidos" in dados
        )
        categorias_mcp = dados.getlist("mcp_categorias_permitidas")
        rascunho.mcp_categorias_permitidas = ",".join(validar_categorias_mcp(categorias_mcp))
        presets_permitidos = dados.getlist("mcp_presets_permitidos")
        rascunho.mcp_presets_permitidos = ",".join(validar_mcp_presets(presets_permitidos))
        presets_proibidos = dados.getlist("mcp_presets_proibidos")
        rascunho.mcp_presets_proibidos = ",".join(validar_mcp_presets(presets_proibidos))

    elif secao == "isolamento":
        micro_vm = "micro_vm_obrigatorio" in dados
        execucao_isolada = "execucao_isolada" in dados
        # Fail-closed: não aceita exigir isolamento que o host não fornece.
        # Valida ANTES de atribuir para não deixar a seção parcialmente salva.
        from permissoes.sandbox import SandboxIndisponivel, validar_isolamento_disponivel

        try:
            validar_isolamento_disponivel(
                micro_vm=micro_vm,
                execucao_isolada=execucao_isolada,
            )
        except SandboxIndisponivel as exc:
            raise ValueError(str(exc)) from exc
        rascunho.micro_vm_obrigatorio = micro_vm
        rascunho.execucao_isolada = execucao_isolada
        rascunho.rede_externa_permitida = "rede_externa_permitida" in dados

    elif secao == "a2a":
        rascunho.a2a_habilitado = "a2a_habilitado" in dados
        rascunho.a2a_autenticacao_obrigatoria = "a2a_autenticacao_obrigatoria" in dados
        rascunho.a2a_circuit_breaker_obrigatorio = "a2a_circuit_breaker_obrigatorio" in dados
        rascunho.a2a_delegacao_dados_sensiveis_permitida = (
            "a2a_delegacao_dados_sensiveis_permitida" in dados
        )
        rascunho.a2a_endpoints_permitidos = dados.get(
            "a2a_endpoints_permitidos", rascunho.a2a_endpoints_permitidos
        )

    elif secao == "plugins":
        rascunho.plugin_habilitado = "plugin_habilitado" in dados
        rascunho.plugin_classificacao_maxima = dados.get(
            "plugin_classificacao_maxima", rascunho.plugin_classificacao_maxima
        )
        rascunho.plugin_checksum_obrigatorio = "plugin_checksum_obrigatorio" in dados
        permissoes = dados.getlist("plugin_permissoes_permitidas")
        rascunho.plugin_permissoes_permitidas = ",".join(validar_permissoes_plugin(permissoes))

    elif secao == "skills":
        rascunho.skill_habilitada = "skill_habilitada" in dados
        rascunho.skill_scan_estatico_obrigatorio = "skill_scan_estatico_obrigatorio" in dados
        rascunho.skill_apenas_sistema_sensivel = "skill_apenas_sistema_sensivel" in dados
        rascunho.skill_dependencias_aprovadas = dados.get(
            "skill_dependencias_aprovadas", rascunho.skill_dependencias_aprovadas
        )

    elif secao == "autonomia":
        rascunho.autonomia_nivel = dados.get("autonomia_nivel", rascunho.autonomia_nivel)
        rascunho.requer_aprovacao_mutacao = "requer_aprovacao_mutacao" in dados

    elif secao == "lgpd":
        rascunho.dados_sensiveis_externo_permitido = "dados_sensiveis_externo_permitido" in dados
        rascunho.anonimizacao_obrigatoria = "anonimizacao_obrigatoria" in dados
        try:
            rascunho.retencao_dias = int(dados.get("retencao_dias", 30))
        except (TypeError, ValueError):
            rascunho.retencao_dias = 30


def _contexto_canvas(tenant, rascunho: PoliticaIA) -> dict:
    """Contexto comum do canvas (GET e pós-POST)."""
    titulos = dict(SECOES)
    resumos = _resumos(rascunho)
    return {
        "tenant": tenant,
        "rascunho": rascunho,
        "politica_ativa": PoliticaIA.objects.filter(tenant=tenant, ativo=True).first(),
        "todas": PoliticaIA.objects.filter(tenant=tenant).order_by("-versao")[:10],
        "secoes": [
            {"slug": slug, "titulo": titulos[slug], "resumo": resumos[slug]} for slug, _ in SECOES
        ],
        "provedores_validos": PROVEDORES_VALIDOS,
        "categorias_tools_validas": CATEGORIAS_TOOLS_VALIDAS,
        "ferramentas_nativas": [
            {"nome": t.nome, "descricao": t.descricao, "categoria": t.categoria}
            for t in listar_ferramentas()
            if t.categoria == "nativo"
        ],
        "permissoes_plugin_opcoes": [
            (perm, PERMISSOES_PLUGIN_LABELS.get(perm, perm)) for perm in PERMISSOES_PLUGIN_VALIDAS
        ],
        "presets_mcp_globais": McpPreset.objects.filter(is_active=True).order_by(
            "categoria", "nome"
        ),
        "categorias_mcp_validas": CATEGORIAS_MCP_VALIDAS,
        "mcp_presets_permitidos_uuids": {
            uuid.UUID(p) for p in rascunho.mcp_presets_permitidos_lista if p
        },
        "mcp_presets_proibidos_uuids": {
            uuid.UUID(p) for p in rascunho.mcp_presets_proibidos_lista if p
        },
        "skills_sincronizadas": _skills_por_ids(rascunho.skills_permitidas_lista),
        "plugins_sincronizados": _plugins_por_ids(rascunho.plugins_permitidos_lista),
        "documento_gerado": gerar_minuta(tenant.name, rascunho),
        "ativacao_trilha": resumo_trilha(tenant),
    }


def _skills_por_ids(ids: list[str]) -> list:
    if not ids:
        return []
    from skills.models import Skill

    try:
        uuids = [uuid.UUID(i) for i in ids]
    except ValueError:
        uuids = []
        for i in ids:
            try:
                uuids.append(uuid.UUID(i))
            except ValueError:
                continue
    return list(Skill.objects.filter(id__in=uuids).order_by("nome"))


def _plugins_por_ids(ids: list[str]) -> list:
    if not ids:
        return []
    from plugin.models import PluginActivation

    try:
        uuids = [uuid.UUID(i) for i in ids]
    except ValueError:
        uuids = []
        for i in ids:
            try:
                uuids.append(uuid.UUID(i))
            except ValueError:
                continue
    return list(
        PluginActivation.objects.filter(id__in=uuids)
        .select_related("preset_origin")
        .order_by("name")
    )


@method_decorator(login_required, name="dispatch")
@method_decorator(requerir_supervisor, name="dispatch")
class PoliticaIADetalheView(View):
    """Canvas único de edição da Política de IA (uma página, N seções)."""

    def get(self, request):
        tenant = tenant_do(request)
        if tenant is None:
            return render(request, "interface_no_code/erro_tenant.html", status=403)
        rascunho = _rascunho_para_edicao(tenant)
        return render(
            request,
            "interface_no_code/politica_ia/canvas.html",
            _contexto_canvas(tenant, rascunho),
        )

    def post(self, request):
        tenant = tenant_do(request)
        if tenant is None:
            return render(request, "interface_no_code/erro_tenant.html", status=403)
        rascunho = _obter_ou_criar_rascunho(request, tenant)
        acao = request.POST.get("acao", "salvar")

        # Aplica todas as seções do formulário único; coleta erros por seção.
        erros: list[tuple[str, str]] = []
        for slug, titulo in SECOES:
            if slug == "publicacao":
                continue
            try:
                _aplicar_secao(rascunho, slug, request.POST)
            except ValueError as exc:
                erros.append((slug, f"{titulo}: {exc}"))

        ancora = request.POST.get("ancora") or ""
        if not ancora.startswith("secao-"):
            ancora = f"secao-{erros[0][0] if erros else 'publicacao'}"

        if acao == "publicar" and not erros:
            # Valida seções obrigatórias — avisa na UI mas não bloqueia a
            # publicação (o bloqueio real é fail-closed nos guardrails do
            # agente: sem provedores/categorias, nada sai para LLM externo).
            politica_ok, secoes_faltando = secoes_obrigatorias_preenchidas(rascunho)
            if not politica_ok:
                for secao in secoes_faltando:
                    messages.warning(
                        request,
                        f"Atenção: {secao} ainda não preenchida. A política será publicada "
                        "mas os agentes ficarão em modo protegido (fail-closed) até completar.",
                    )
            try:
                with transaction.atomic():
                    rascunho.documento_gerado = gerar_minuta(tenant.name, rascunho)
                    publicar(rascunho, usuario=request.user)
                messages.success(
                    request,
                    "Política de IA publicada com sucesso. A Empresa foi liberada; "
                    "continue a ativação pelas próximas etapas.",
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect(f"{reverse('interface_no_code:politica_ia_detalhe')}#{ancora}")
            # Publicou: libera o gate e retorna à trilha para avançar.
            return redirect("interface_no_code:politica_ia_detalhe")

        # Salva (inclusive quando há erros: as seções válidas são preservadas).
        rascunho.atualizado_por = request.user
        rascunho.save()

        destino = reverse("interface_no_code:politica_ia_detalhe")
        if erros:
            for _slug, msg in erros:
                messages.error(request, msg)
            return redirect(f"{destino}#{ancora}")

        messages.success(request, "Alterações salvas. O documento foi atualizado.")
        return redirect(f"{destino}#{ancora}")


class PoliticaIAFluxoView(View):
    """Compatibilidade: o antigo fluxo de 10 etapas virou canvas único."""

    def get(self, request, etapa=None):
        return redirect("interface_no_code:politica_ia_detalhe")

    def post(self, request, etapa=None):
        return redirect("interface_no_code:politica_ia_detalhe")


@method_decorator(login_required, name="dispatch")
@method_decorator(requerir_supervisor, name="dispatch")
class AtivacaoTrilhaAcaoView(View):
    """Atualiza status manual de uma etapa da trilha (2–5): pular ou retomar."""

    def post(self, request, etapa: int, acao: str):
        tenant = tenant_do(request)
        if tenant is None:
            return render(request, "interface_no_code/erro_tenant.html", status=403)
        if acao == "pular":
            status = AtivacaoTrilhaEtapa.STATUS_PULADA
        elif acao == "retomar":
            status = AtivacaoTrilhaEtapa.STATUS_PENDENTE
        else:
            messages.error(request, "Ação inválida.")
            return redirect("interface_no_code:politica_ia_detalhe")

        try:
            definir_status_etapa(tenant, etapa, status)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("interface_no_code:politica_ia_detalhe")

        if status == AtivacaoTrilhaEtapa.STATUS_PULADA:
            messages.success(request, "Etapa marcada como pendência. Você pode retomar depois.")
        else:
            messages.success(request, "Etapa retomada. Continue quando quiser.")
        return redirect(f"{reverse('interface_no_code:politica_ia_detalhe')}#ativacao-trilha")


@method_decorator(login_required, name="dispatch")
@method_decorator(requerir_supervisor, name="dispatch")
class ValidarPoliticaIAView(View):
    """Valida a Política de IA do tenant.

    O responsável da empresa lê o documento formatado no pop-up e, ao
    aprovar, registra quem validou e quando. Sem validação, a política
    não é considerada formalmente aceita pelo tenant.
    """

    def post(self, request):
        tenant = tenant_do(request)
        if tenant is None:
            return render(request, "interface_no_code/erro_tenant.html", status=403)

        politica = PoliticaIA.objects.filter(tenant=tenant, ativo=True).order_by("-versao").first()
        if politica is None:
            messages.error(request, "Não há política publicada para validar.")
            return redirect("interface_no_code:politica_ia_detalhe")

        acao = request.POST.get("acao")
        if acao == "aprovar":
            politica.validada_em = timezone.now()
            politica.validada_por = request.user
            politica.save(update_fields=["validada_em", "validada_por"])
            messages.success(
                request,
                f"Política de IA validada por {request.user.get_full_name() or request.user.username}.",
            )
        else:
            messages.error(request, "Ação inválida.")

        return redirect("interface_no_code:politica_ia_detalhe")
