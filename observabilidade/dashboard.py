# TRACE: 008-alta-coesao-baixo-acoplamento | Dashboard de observabilidade — views para embed do Phoenix. | sha256:f7cd951c
"""Dashboard de observabilidade — views para embed do Phoenix.

Fornece views Django que embebedam o dashboard do Arize Phoenix
e mostram metricas agregadas de observabilidade.
"""

from __future__ import annotations

import logging
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import render

logger = logging.getLogger(__name__)


def _employee_do_requerente(request) -> object | None:
    """Employee do usuário logado (ou ``None``)."""
    return getattr(request.user, "employee", None)


def _pode_ver_observabilidade(request) -> bool:
    """Quem enxerga observabilidade: superuser da plataforma, admin de
    departamento/tenant ou governance com ``pode_ver_auditoria``.

    O superuser é avaliado **primeiro**: ele é admin da plataforma e
    normalmente não tem registro ``Employee`` (vem de ``createsuperuser``).
    """
    if getattr(request.user, "is_superuser", False):
        return True
    employee = _employee_do_requerente(request)
    if not employee:
        return False
    if employee.is_department_admin or employee.is_tenant_admin:
        return True
    nivel = getattr(employee, "governance_level", None)
    return bool(nivel and nivel.pode_ver_auditoria)


def requerir_observabilidade(view_func):
    """Autenticado + permissão de auditoria nas views de observabilidade."""

    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not _pode_ver_observabilidade(request):
            return HttpResponseForbidden("Acesso restrito a observabilidade.")
        return view_func(request, *args, **kwargs)

    return wrapper


def _tenant_permitido(request, tenant_id: str) -> bool:
    """Só o proprio tenant (ou superuser) enxerga as métricas dele (T182)."""
    if request.user.is_superuser:
        return True
    employee = _employee_do_requerente(request)
    if employee is None:
        return False
    return str(employee.department.tenant_id) == str(tenant_id)


@requerir_observabilidade
def dashboard_observabilidade(request: HttpRequest):
    """View principal do dashboard de observabilidade.

    Embebeda o Phoenix via iframe ou mostra metricas basicas
    quando Phoenix nao esta disponivel.
    """
    phoenix_host = getattr(settings, "PHOENIX_HOST", "localhost")
    phoenix_port = getattr(settings, "PHOENIX_PORT", 6006)
    phoenix_url = f"http://{phoenix_host}:{phoenix_port}"

    eventos_financeiros = []
    transacoes_financeiras = []
    employee = _employee_do_requerente(request)
    tenant_id = employee.department.tenant_id if employee is not None else None
    if tenant_id is not None:
        from agente_runtime.models import AgentTraceEvent
        from auditoria.models import TransacaoFinanceira

        eventos_financeiros = list(
            AgentTraceEvent.objects.filter(
                no="financeiro",
                session__employee__department__tenant_id=tenant_id,
            )
            .select_related("session")
            .order_by("-created_at")[:20]
        )
        transacoes_financeiras = list(
            TransacaoFinanceira.objects.filter(tenant_id=tenant_id)
            .select_related("department", "aprovador")
            .order_by("-created_at")[:20]
        )

    context = {
        "phoenix_url": phoenix_url,
        "phoenix_habilitado": getattr(settings, "PHOENIX_HABILITADO", False),
        "eventos_financeiros": eventos_financeiros,
        "transacoes_financeiras": transacoes_financeiras,
    }
    return render(request, "observabilidade/dashboard.html", context)


@requerir_observabilidade
def metricas_tenant(request: HttpRequest, tenant_id: str):
    """API: metricas agregadas de um tenant.

    Escopado ao tenant do requerente: pedir o id de outra empresa devolve
    403 em vez dos numeros dela (T182).
    """
    from datetime import timedelta

    from django.db.models import Avg, Count, Sum
    from django.utils import timezone

    from agente_runtime.models import AgentTraceEvent, CustoRecurso

    if not _tenant_permitido(request, tenant_id):
        return HttpResponseForbidden("Tenant diferente do seu nao pode ser consultado.")

    periodo = int(request.GET.get("dias", 7))
    inicio = timezone.now() - timedelta(days=periodo)

    custos = CustoRecurso.objects.filter(
        tenant_id=tenant_id, recurso="llm", created_at__gte=inicio
    ).aggregate(
        total_custo=Sum("custo"),
        total_tokens=Sum("quantidade"),
        total_chamadas=Count("id"),
    )

    latencias = AgentTraceEvent.objects.filter(
        tipo="llm", duracao_ms__isnull=False, created_at__gte=inicio
    ).aggregate(
        latencia_media=Avg("duracao_ms"),
    )

    return JsonResponse(
        {
            "tenant_id": tenant_id,
            "periodo_dias": periodo,
            "custos": custos,
            "latencias": latencias,
        }
    )


@requerir_observabilidade
def metricas_agente(request: HttpRequest, agent_template_id: str):
    """API: metricas agregadas de um agente (restrito ao tenant do agente)."""
    from datetime import timedelta

    from django.db.models import Avg, Count, Sum
    from django.utils import timezone

    from agente_runtime.models import AgentTemplate, AgentTraceEvent, CustoRecurso

    # AgentTemplate usa o Manager padrão (não filtra por tenant): o escopo é
    # conferido logo abaixo contra o tenant do requerente (T182).
    agente = AgentTemplate.objects.filter(pk=agent_template_id).only("id", "department").first()
    if agente is None or not _tenant_permitido(request, agente.department.tenant_id):
        return HttpResponseForbidden("Agente de outro tenant.")

    periodo = int(request.GET.get("dias", 7))
    inicio = timezone.now() - timedelta(days=periodo)

    custos = CustoRecurso.objects.filter(
        agent_template_id=agent_template_id,
        recurso="llm",
        created_at__gte=inicio,
    ).aggregate(
        total_custo=Sum("custo"),
        total_tokens=Sum("quantidade"),
        total_chamadas=Count("id"),
    )

    latencias = AgentTraceEvent.objects.filter(
        session__agent_template_id=agent_template_id,
        tipo="llm",
        duracao_ms__isnull=False,
        created_at__gte=inicio,
    ).aggregate(
        latencia_media=Avg("duracao_ms"),
    )

    return JsonResponse(
        {
            "agent_template_id": agent_template_id,
            "periodo_dias": periodo,
            "custos": custos,
            "latencias": latencias,
        }
    )
