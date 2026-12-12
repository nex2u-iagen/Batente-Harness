# TRACE: 008-alta-coesao-baixo-acoplamento | Context processors da interface no-code. | sha256:07c78c1e
"""Context processors da interface no-code.

Fornece a árvore hierárquica Empresa → Departamentos → Agentes para a
navegação lateral (organograma) e a identidade da marca Batente.
"""

from django.conf import settings

from harness_base_pme.versao import versao_atual


def organograma(request):
    """Árvore de departamentos e agentes do tenant do usuário logado."""
    tree = []
    emp = getattr(request.user, "employee", None)
    if not (request.user.is_authenticated and emp):
        return {"organograma": tree}

    tenant = emp.department.tenant
    from agente_runtime.models import AgentTemplate
    from multi_tenant.models import Department

    departamentos = list(Department.objects.filter(tenant=tenant).order_by("name"))
    agentes_por_depto = {}
    for template in AgentTemplate.objects.filter(department__tenant=tenant).order_by(
        "department_id", "name"
    ):
        agentes_por_depto.setdefault(template.department_id, []).append(template)

    for depto in departamentos:
        tree.append(
            {
                "nome": depto.name,
                "supervisor": depto.supervisor_agent.name if depto.supervisor_agent else None,
                "agentes": [
                    {
                        "id": a.id,
                        "nome": a.name,
                        "cargo": a.role or "—",
                        "status": a.life_status,
                    }
                    for a in agentes_por_depto.get(depto.id, [])
                ],
            }
        )
    return {"organograma": tree}


def shell_prontidao(request):
    """Sinais mínimos de prontidão da Empresa para o shell (S1).

    Best-effort: não falha se modelos/relações não existirem.
    """
    data = {
        "politica_ativa": False,
        "politica_versao": None,
        "llm_conectado": False,
        "colaboradores_ativos": 0,
        "conhecimento_indexando": 0,
        "integracoes_ativas": 0,
        "pendencias_trilha": 0,
    }
    user = getattr(request, "user", None)
    tenant = getattr(request, "tenant", None)
    if not (user and getattr(user, "is_authenticated", False) and tenant):
        return {"shell_prontidao": data}

    try:
        from interface_no_code.models import PoliticaIA

        politica = (
            PoliticaIA.objects.filter(tenant=tenant, ativo=True)
            .order_by("-versao", "-atualizado_em")
            .first()
        )
        if politica:
            data["politica_ativa"] = True
            data["politica_versao"] = getattr(politica, "versao", None)
    except Exception:
        pass

    try:
        from agente_runtime.models import AgentTemplate

        qs = AgentTemplate.objects.filter(department__tenant=tenant)
        if hasattr(AgentTemplate, "STATUS_ATIVO"):
            qs = qs.filter(status=getattr(AgentTemplate, "STATUS_ATIVO", "ACTIVE"))
        elif hasattr(AgentTemplate, "life_status"):
            qs = qs.filter(life_status__in=["ATIVO", "PRONTO", "ACTIVE"])
        data["colaboradores_ativos"] = qs.count()
    except Exception:
        pass

    try:
        from billing_byok.models import TenantByokConfig, TenantModelConfig

        data["llm_conectado"] = bool(
            TenantModelConfig.objects.filter(tenant=tenant, is_active=True).exists()
            or TenantByokConfig.objects.filter(tenant=tenant)
            .exclude(byok_api_key_vault_ref="")
            .exists()
            or TenantByokConfig.objects.filter(tenant=tenant)
            .exclude(platform_api_key_vault_ref="")
            .exists()
        )
    except Exception:
        pass

    try:
        from rag.models import DocumentoRAG

        data["conhecimento_indexando"] = DocumentoRAG.objects.filter(
            tenant=tenant, status__in=["PROCESSANDO", "PENDENTE", "INDEXANDO"]
        ).count()
    except Exception:
        pass

    try:
        integracoes = 0
        try:
            from mcp_hub.models import MCPConnector

            integracoes += MCPConnector.objects.filter(tenant=tenant, ativo=True).count()
        except Exception:
            pass
        try:
            from ferramentas.models import RestToolConfig

            integracoes += RestToolConfig.objects.filter(tenant=tenant, ativo=True).count()
        except Exception:
            pass
        data["integracoes_ativas"] = integracoes
    except Exception:
        pass

    # Trilha persistida: ainda não implementada (O2). Pendência informativa.
    data["pendencias_trilha"] = 0 if data["politica_ativa"] else 1
    return {"shell_prontidao": data}


def marca(request):
    """Identidade da marca Batente para todos os templates.

    Expoe constantes unicas (nome, slogan oficial, slogan informal)
    evitando hardcode de strings da marca em cada tela.
    """
    return {
        "site_nome": getattr(settings, "SITE_NOME", "Batente"),
        "site_slogan_oficial": getattr(settings, "SITE_SLOGAN_OFICIAL", "IA que pega no Batente"),
        "site_slogan_informal": getattr(settings, "SITE_SLOGAN_INFORMAL", "Bora pro batente!"),
        # Sem HARNESS_VERSION explícita, a UI acompanha a fonte única (pyproject).
        "site_versao": getattr(settings, "HARNESS_VERSION", None) or versao_atual(),
    }
