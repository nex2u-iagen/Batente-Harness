# TRACE: 008-alta-coesao-baixo-acoplamento | Service da Política de IA: etapas do fluxo guiado, geração da minuta padrão, | sha256:0296edb0
# TRACE: politica-ia | Service de orquestração da Política de IA por tenant | sha256:pendente
"""Service da Política de IA: etapas do fluxo guiado, geração da minuta padrão,
validação de provedores e verificação de conformidade (guardrails).

Princípio de menor privilégio: tudo começa desabilitado. O administrador do
tenant opta explicitamente por cada provedor, tool, categoria e ação.
"""

from __future__ import annotations

from typing import Any

from billing_byok.services.roteador import PROVEDORES_BYOK, PROVEDORES_PLATAFORMA
from interface_no_code.models import PoliticaIA

# Slugs válidos de provedores (BYOK + plataforma), usados para validar o flagbox.
PROVEDORES_VALIDOS = sorted(set(PROVEDORES_BYOK.keys()) | set(PROVEDORES_PLATAFORMA.keys()))

# Categorias de tools válidas.
CATEGORIAS_TOOLS_VALIDAS = (
    "leitura",
    "escrita",
    "exclusao",
    "rede_externa",
    "sistema",
)

# Categorias de MCP válidas (de mcp_hub.models.McpPreset.CATEGORIAS).
CATEGORIAS_MCP_VALIDAS = (
    "email",
    "docs",
    "messaging",
    "gestao",
    "code",
    "financeiro",
    "crm",
    "busca",
    "dados",
    "infra",
    "monitor",
    "fiscal",
    "juridico",
    "agro",
    "outros",
)

# Permissões de plugin válidas.
PERMISSOES_PLUGIN_VALIDAS = (
    "sandbox:execute",
    "network:egress",
    "fs:write",
)


def validar_provedores(slugs: list[str]) -> list[str]:
    """Valida que todos os slugs informados são provedores conhecidos.

    Retorna a lista normalizada (lowercase, sem vazios). Levanta ValueError se
    algum slug não for reconhecido.
    """
    normalizados = [s.strip().lower() for s in slugs if s.strip()]
    invalidos = [s for s in normalizados if s not in PROVEDORES_VALIDOS]
    if invalidos:
        raise ValueError(f"Provedores não reconhecidos: {', '.join(invalidos)}")
    return normalizados


def validar_categorias_tools(categorias: list[str]) -> list[str]:
    """Valida categorias de tools."""
    normalizados = [c.strip().lower() for c in categorias if c.strip()]
    invalidos = [c for c in normalizados if c not in CATEGORIAS_TOOLS_VALIDAS]
    if invalidos:
        raise ValueError(f"Categorias de tools inválidas: {', '.join(invalidos)}")
    return normalizados


def validar_tools_nativas(nomes: list[str]) -> list[str]:
    """Valida que todos os nomes informados são ferramentas nativas registradas.

    Retorna a lista normalizada (lowercase, sem vazios). Levanta ValueError se
    algum nome não for uma tool nativa conhecida.
    """
    from ferramentas.toolbus import listar_ferramentas

    nomes_validos = {t.nome.lower() for t in listar_ferramentas() if t.categoria == "nativo"}
    normalizados = [n.strip().lower() for n in nomes if n.strip()]
    invalidos = [n for n in normalizados if n not in nomes_validos]
    if invalidos:
        raise ValueError(f"Tools nativas não reconhecidas: {', '.join(invalidos)}")
    return normalizados


def validar_permissoes_plugin(permissoes: list[str]) -> list[str]:
    """Valida permissões de plugin."""
    normalizados = [p.strip().lower() for p in permissoes if p.strip()]
    invalidos = [p for p in normalizados if p not in PERMISSOES_PLUGIN_VALIDAS]
    if invalidos:
        raise ValueError(f"Permissões de plugin inválidas: {', '.join(invalidos)}")
    return normalizados


def validar_categorias_mcp(categorias: list[str]) -> list[str]:
    """Valida categorias de MCP."""
    normalizados = [c.strip().lower() for c in categorias if c.strip()]
    invalidos = [c for c in normalizados if c not in CATEGORIAS_MCP_VALIDAS]
    if invalidos:
        raise ValueError(f"Categorias de MCP inválidas: {', '.join(invalidos)}")
    return normalizados


def validar_mcp_presets(ids_preset: list[str]) -> list[str]:
    """Valida que todos os IDs de preset MCP informados existem no catálogo global.

    Retorna a lista normalizada (sem vazios). Levanta ValueError se algum ID
    não for reconhecido.
    """
    from mcp_hub.models import McpPreset

    normalizados = [p.strip() for p in ids_preset if p.strip()]
    if not normalizados:
        return []
    existentes = {
        str(pk) for pk in McpPreset.objects.filter(id__in=normalizados).values_list("id", flat=True)
    }
    invalidos = [p for p in normalizados if p not in existentes]
    if invalidos:
        raise ValueError(f"Presets MCP não reconhecidos: {', '.join(invalidos)}")
    return normalizados


def politica_ativa_ou_erro(tenant_id) -> PoliticaIA | None:
    """Retorna a política ativa do tenant ou None se não existir."""
    try:
        return PoliticaIA.objects.get(tenant_id=tenant_id, ativo=True)
    except PoliticaIA.DoesNotExist:
        return None


def gerar_minuta(tenant_nome: str, politica: PoliticaIA) -> str:
    """Gera a minuta padrão da política a partir das seleções do admin.

    Não usa LLM: é um template preenchido com as flags, garantindo
    rastreabilidade e conformidade com ISO 42001 / PL 2338 / LGPD.

    O texto é gerado em formato puro (sem marcação Markdown), seguindo o
    padrão de redação de contratos (estilo ABNT), pronto para leitura
    direta pelo usuário.
    """

    def lista_ou(valor: list[str], texto_vazio: str) -> str:
        return ", ".join(valor) if valor else texto_vazio

    def sim_nao(valor: bool) -> str:
        return "Sim" if valor else "Não"

    def permitido_ou_nao(valor: bool) -> str:
        return "Permitido" if valor else "Não permitido"

    linhas: list[str] = []

    linhas.append("POLÍTICA DE IA — Tenant: " + tenant_nome)
    linhas.append("")
    linhas.append("Versão: " + str(politica.versao))
    linhas.append("Status: " + ("Ativa" if politica.ativo else "Rascunho"))
    linhas.append(
        "Última atualização: "
        + (politica.atualizado_em.strftime("%d/%m/%Y %H:%M") if politica.atualizado_em else "-")
    )
    linhas.append("Princípio: Menor privilégio — nenhum recurso está liberado por padrão.")
    linhas.append("")
    linhas.append("=" * 72)
    linhas.append("")

    linhas.append("1. Propósito e Conformidade")
    linhas.append("")
    linhas.append(
        "Esta política estabelece as regras de uso de inteligência artificial, "
        "modelos de linguagem (LLM) e agentes autônomos dentro do ambiente "
        "Batente do tenant " + tenant_nome + ". Está alinhada aos princípios de:"
    )
    linhas.append("")
    linhas.append("- LGPD (Lei Geral de Proteção de Dados)")
    linhas.append(
        "- PL 2338/2023 (Brasil — Inteligência Artificial), nível de risco: "
        + str(politica.nivel_risco_pl2338)
    )
    alinhado = "alinhado" if politica.iso_42001_alinhado else "não alinhado"
    linhas.append("- ISO/IEC 42001 (Sistema de Gestão de IA): " + alinhado)
    linhas.append("")
    linhas.append(
        "Nenhum recurso está liberado por padrão. O administrador do tenant opta "
        "explicitamente por cada provedor, tool, categoria e ação."
    )
    linhas.append("")

    linhas.append("2. Provedores de LLM Autorizados")
    linhas.append("")
    linhas.append(
        "Apenas os provedores listados abaixo podem receber processamento externo. "
        "Modelos específicos não são restritos individualmente; cabe ao provedor "
        "garantir conformidade."
    )
    linhas.append("")
    linhas.append(
        "- " + lista_ou(politica.provedores_lista, "Nenhum provedor autorizado (fail-closed).")
    )
    linhas.append("")

    linhas.append("3. Tools e Capacidades dos Agentes")
    linhas.append("")
    linhas.append("3.1 Categorias permitidas")
    linhas.append(
        "- " + lista_ou(politica.categorias_tools_lista, "Nenhuma categoria de tool autorizada.")
    )
    linhas.append("")
    linhas.append("3.2 Tools proibidas (lista nominal)")
    linhas.append(
        "- " + lista_ou(politica.tools_proibidas_lista, "Nenhuma tool expressamente proibida.")
    )
    linhas.append("")
    linhas.append("Em caso de conflito entre permissão e proibição, a proibição prevalece.")
    linhas.append("")

    linhas.append("4. Isolamento e Execução")
    linhas.append("")
    linhas.append("- Micro VM obrigatória: " + sim_nao(politica.micro_vm_obrigatorio))
    linhas.append("- Execução isolada: " + sim_nao(politica.execucao_isolada))
    linhas.append(
        "- Rede externa permitida para tools do agente: " + sim_nao(politica.rede_externa_permitida)
    )
    linhas.append("")

    linhas.append("5. Autonomia e Aprovação Humana")
    linhas.append("")
    linhas.append("- Nível de autonomia: " + politica.get_autonomia_nivel_display())
    linhas.append(
        "- Requer aprovação humana para ações mutáveis: "
        + sim_nao(politica.requer_aprovacao_mutacao)
    )
    linhas.append("")

    linhas.append("6. Dados Pessoais e Privacidade (LGPD)")
    linhas.append("")
    linhas.append(
        "- Envio de dados sensíveis para provedores externos: "
        + permitido_ou_nao(politica.dados_sensiveis_externo_permitido)
    )
    linhas.append("- Anonimização obrigatória: " + sim_nao(politica.anonimizacao_obrigatoria))
    linhas.append("- Retenção de logs e sessões: " + str(politica.retencao_dias) + " dias")
    linhas.append("")

    linhas.append("7. A2A (Agent-to-Agent)")
    linhas.append("")
    linhas.append("- Habilitado: " + sim_nao(politica.a2a_habilitado))
    linhas.append("- Autenticação obrigatória: " + sim_nao(politica.a2a_autenticacao_obrigatoria))
    linhas.append(
        "- Circuit breaker obrigatório: " + sim_nao(politica.a2a_circuit_breaker_obrigatorio)
    )
    linhas.append(
        "- Delegação de dados sensíveis via A2A: "
        + sim_nao(politica.a2a_delegacao_dados_sensiveis_permitida)
    )
    linhas.append("- Endpoints permitidos: " + lista_ou(politica.a2a_endpoints_lista, "Nenhum"))
    linhas.append("")

    linhas.append("8. Plugins")
    linhas.append("")
    linhas.append("- Habilitados: " + sim_nao(politica.plugin_habilitado))
    linhas.append(
        "- Classificação máxima de segurança: "
        + str(politica.get_plugin_classificacao_maxima_display())
    )
    linhas.append(
        "- Checksum SHA-256 obrigatório: " + sim_nao(politica.plugin_checksum_obrigatorio)
    )
    linhas.append(
        "- Permissões permitidas: " + lista_ou(politica.plugin_permissoes_lista, "Nenhuma")
    )
    linhas.append("")

    linhas.append("9. Skills")
    linhas.append("")
    linhas.append("- Skills customizadas habilitadas: " + sim_nao(politica.skill_habilitada))
    linhas.append(
        "- Scan estático de SKILL.md obrigatório: "
        + sim_nao(politica.skill_scan_estatico_obrigatorio)
    )
    linhas.append(
        "- Dependências aprovadas: " + lista_ou(politica.skill_dependencias_lista, "Nenhuma")
    )
    linhas.append(
        "- Apenas skills do sistema acessam recursos sensíveis: "
        + sim_nao(politica.skill_apenas_sistema_sensivel)
    )
    linhas.append("")

    linhas.append("10. MCPs (Conectores Externos)")
    linhas.append("")
    linhas.append("- Conexões MCP habilitadas: " + sim_nao(politica.mcp_habilitado))
    linhas.append(
        "- Conectores MCP customizados (sem preset) permitidos: "
        + sim_nao(politica.mcp_conectores_customizados_permitidos)
    )
    linhas.append(
        "- Categorias permitidas: "
        + lista_ou(
            politica.mcp_categorias_lista, "Nenhuma categoria de MCP autorizada (fail-closed)."
        )
    )
    linhas.append(
        "- Presets MCP permitidos: "
        + lista_ou(
            [str(p) for p in politica.mcp_presets_permitidos_lista],
            "Nenhum preset MCP autorizado (fail-closed).",
        )
    )
    linhas.append(
        "- Presets MCP proibidos: "
        + lista_ou(
            [str(p) for p in politica.mcp_presets_proibidos_lista],
            "Nenhum preset MCP expressamente proibido.",
        )
    )
    linhas.append("")
    linhas.append(
        "Em caso de conflito entre permissão e proibição de preset, a proibição prevalece."
    )
    linhas.append("")

    linhas.append("11. Auditoria e Revisão")
    linhas.append("")
    linhas.append("- Auditoria obrigatória: " + sim_nao(politica.auditoria_obrigatoria))
    linhas.append(
        "- Revisão periódica da política: a cada " + str(politica.revisao_periodica_dias) + " dias"
    )
    linhas.append("")

    linhas.append("12. Aplicação Técnica (Guardrails)")
    linhas.append("")
    linhas.append(
        "Esta política é aplicada automaticamente em tempo real pelos guardrails do Batente:"
    )
    linhas.append("")
    linhas.append("1. Bloqueio de provedores de LLM não listados na seção 2.")
    linhas.append(
        "2. Bloqueio de tools em categorias não autorizadas ou na lista nominal proibida."
    )
    linhas.append("3. Ativação de micro VM quando configurado.")
    linhas.append("4. Pausa para aprovação humana em ações mutáveis, quando exigido.")
    linhas.append(
        "5. Bloqueio de envio de dados sensíveis para provedores externos, quando não permitido."
    )
    linhas.append("6. Bloqueio de conexões A2A não autenticadas ou endpoints não permitidos.")
    linhas.append(
        "7. Bloqueio de plugins acima da classificação máxima ou sem checksum de integridade."
    )
    linhas.append("8. Bloqueio de skills com padrões perigosos ou dependências não aprovadas.")
    linhas.append("")
    linhas.append(
        "Todas as decisões de bloqueio ou liberação são registradas para fins de "
        "auditoria e rastreabilidade."
    )
    linhas.append("")
    linhas.append("-" * 72)
    linhas.append("")
    linhas.append(
        "Documento gerado pelo módulo de Política de IA do Batente. Não editar "
        "manualmente; alterações devem ser feitas pela interface de configuração do tenant."
    )

    return "\n".join(linhas)


def dados_para_estado(politica: PoliticaIA | None) -> dict[str, Any]:
    """Devolve o dicionário da política para injeção no state_data do grafo.

    Retorna dicionário vazio (fail-closed) se não houver política ativa.
    """
    if politica is None:
        return {}
    return politica.to_dict()


def criar_rascunho(tenant_id, usuario=None) -> PoliticaIA:
    """Cria um rascunho de política para o tenant (ativa=False).

    Se já existir uma versão ativa, o novo rascunho recebe versao + 1.
    """
    ultima = PoliticaIA.objects.filter(tenant_id=tenant_id).order_by("-versao").first()
    proxima_versao = (ultima.versao + 1) if ultima else 1

    return PoliticaIA.objects.create(
        tenant_id=tenant_id,
        versao=proxima_versao,
        ativo=False,
        atualizado_por=usuario,
    )


def publicar(politica: PoliticaIA, usuario=None) -> PoliticaIA:
    """Marca a política como ativa, desativando versões anteriores do tenant.

    Fail-closed (issue #9): não publica exigência de micro-VM/execução
    isolada que o ambiente não consegue honrar — o runtime bloquearia as
    tools sensíveis, então a promessa não pode ser ativada silenciosamente.
    """
    from permissoes.sandbox import SandboxIndisponivel, validar_isolamento_disponivel

    try:
        validar_isolamento_disponivel(
            micro_vm=politica.micro_vm_obrigatorio,
            execucao_isolada=politica.execucao_isolada,
        )
    except SandboxIndisponivel as exc:
        raise ValueError(
            f"Não é possível publicar a política: {exc} "
            "Desmarque a exigência de isolamento ou configure a sandbox."
        ) from exc

    PoliticaIA.objects.filter(tenant=politica.tenant, ativo=True).update(ativo=False)
    politica.ativo = True
    politica.atualizado_por = usuario
    # Limpa pendências vindas do painel: a publicação consolida o rascunho.
    politica.pendente_publicacao = False
    politica.save()
    return politica


def secoes_obrigatorias_preenchidas(politica: PoliticaIA) -> tuple[bool, list[str]]:
    """Verifica se as seções obrigatórias da política estão preenchidas.

    Retorna ``(ok, faltando)``. Quando ``ok`` é False, ``faltando`` lista
    os nomes das seções obrigatórias ainda vazias. A publicação só é
    liberada quando todas as obrigatórias estão preenchidas.

    Seções obrigatórias:
    - provedores_permitidos (sem provedor = fail-closed total)
    - categorias_tools_permitidas (sem categoria = fail-closed total)

    Seções opcionais (podem ficar vazias):
    - tools_proibidas, tools_nativas_permitidas
    - micro_vm_obrigatorio, execucao_isolada, rede_externa_permitida
    - autonomia_nivel, requer_aprovacao_mutacao
    - dados_sensiveis_externo_permitido, anonimizacao_obrigatoria, retencao_dias
    - a2a_*, plugin_*, skill_*, mcp_*
    """
    faltando: list[str] = []

    provedores = politica.provedores_lista if hasattr(politica, "provedores_lista") else []
    categorias = (
        politica.categorias_tools_lista if hasattr(politica, "categorias_tools_lista") else []
    )

    if not provedores:
        faltando.append("Provedores de LLM (pelo menos um é obrigatório)")
    if not categorias:
        faltando.append("Categorias de tools (pelo menos uma é obrigatória)")

    return (len(faltando) == 0, faltando)
