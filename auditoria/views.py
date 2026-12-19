# TRACE: 008-alta-coesao-baixo-acoplamento | Dashboard auditoria, timeline, grafo, score | sha256:f72c371c
"""Views do app de auditoria.

Dashboard completo com: KPIs, ultimas sessoes com I/O, alertas de seguranca,
gate decisions, consumo por agente, score de conformidade LGPD/PL2338.
Timeline vertical e visao em grafo de sessoes.
Controle de acesso via GovernanceLevel.pode_ver_auditoria.
"""

import csv
import json
import logging
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from interface_no_code.permissoes_ui import (
    e_supervisor,
    requerir_supervisor,
    tenant_do,
)
from observabilidade.evals import classificar_risco_tenant

logger = logging.getLogger(__name__)


def _verificar_permissao_auditoria(request):
    """Verifica se o usuario tem permissao para ver auditoria.

    O superuser da plataforma entra **primeiro**: ele é criado por
    `createsuperuser` e normalmente não tem registro `Employee` — exigir
    vínculo antes deny negava o painel a quem administra a plataforma (mesma
    regra do portal `super_admin` e do dashboard de observabilidade).
    """
    if getattr(request.user, "is_superuser", False):
        return True
    employee = getattr(request.user, "employee", None)
    if not employee:
        return False
    if e_supervisor(request):
        return True
    nivel = getattr(employee, "governance_level", None)
    return bool(nivel and nivel.pode_ver_auditoria)


def requerir_auditoria(view_func):
    """Decorator: supervisor, superuser ou governance com pode_ver_auditoria."""

    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not _verificar_permissao_auditoria(request):
            return HttpResponseForbidden("Acesso restrito a auditoria.")
        return view_func(request, *args, **kwargs)

    return wrapper


def _calcular_score_conformidade(tenant):
    """Calcula score de conformidade LGPD + PL 2338/2023.

    Metricas (1.0 = conforme; "nao se aplica" conta como conforme):
      1. Anonimizacao: % de logs vencidos ja anonimizados
      2. Retencao: % de registros dentro do prazo de retencao
      3. Risco: % de agentes com nivel_risco classificado (persistido)
      4. Explicabilidade: % de sessoes com registro de decisao (SessionIO)
      5. Supervisao: % de chamadas a tools mutaveis cobertas por aprovacao
      6. Verificacao: % de sessoes que exigiam verificacao com resultado pass

    Returns:
        dict com score (0-100), classificacao, e detalhes por criterio.
    """
    from agente_runtime.models import AgentSession, AgentTemplate
    from auditoria.models import SessionIO
    from observabilidade.compliance import (
        pct_dentro_retencao,
        pct_logs_vencidos_anonimizados,
    )
    from verificacao.models import VerificationResult

    criterios = []

    # LGPD - Anonimizacao (25%): % de logs vencidos sem dados sensiveis em claro
    try:
        valor = pct_logs_vencidos_anonimizados(str(tenant.id), dias=90)
    except Exception:
        valor = 0.0
    criterios.append(
        {
            "nome": "LGPD - Anonimizacao",
            "peso": 25,
            "valor": valor,
            "descricao": "Logs vencidos (90d+) com dados pessoais ja anonimizados",
        }
    )

    # LGPD - Retencao (15%): % de registros dentro do prazo de retencao
    try:
        valor = pct_dentro_retencao(str(tenant.id), dias=90)
    except Exception:
        valor = 0.0
    criterios.append(
        {
            "nome": "LGPD - Retencao",
            "peso": 15,
            "valor": valor,
            "descricao": "Registros (traces + custos) dentro da politica de retencao (90d)",
        }
    )

    # PL 2338 - Classificacao de risco (20%): auto-classify unclassified agents
    classificar_risco_tenant(tenant)

    # PL 2338 - Classificacao de risco (20%): % de agentes com risco persistido
    agentes = AgentTemplate.objects.filter(department__tenant=tenant, is_active=True)
    total_agentes = agentes.count()
    if total_agentes == 0:
        valor = 1.0
    else:
        valor = agentes.exclude(nivel_risco="").count() / total_agentes
    criterios.append(
        {
            "nome": "PL 2338 - Classificacao de risco",
            "peso": 20,
            "valor": valor,
            "descricao": "Agentes com nivel de risco registrado (PL 2338/2023)",
        }
    )

    # PL 2338 - Explicabilidade (15%): % de sessoes com registro de decisao
    sessoes_tenant = AgentSession.objects.filter(agent_template__department__tenant=tenant)
    total_sessoes = sessoes_tenant.count()
    if total_sessoes == 0:
        valor = 1.0
    else:
        explicaveis = (
            SessionIO.objects.filter(
                session__agent_template__department__tenant=tenant,
                papel__in=["intermediate", "gate_output"],
            )
            .values("session")
            .distinct()
            .count()
        )
        valor = explicaveis / total_sessoes
    criterios.append(
        {
            "nome": "PL 2338 - Explicabilidade",
            "peso": 15,
            "valor": valor,
            "descricao": "Sessoes com raciocinio/decisao registrados (SessionIO)",
        }
    )

    # PL 2338 - Supervisao humana (15%): % de tools mutaveis cobertas por aprovacao
    try:
        valor = _pct_tools_mutaveis_supervisionadas(tenant)
    except Exception:
        valor = 0.0
    criterios.append(
        {
            "nome": "PL 2338 - Supervisao humana",
            "peso": 15,
            "valor": valor,
            "descricao": "Chamadas a ferramentas mutaveis que passaram por gate humano",
        }
    )

    # Precisao - Verificacao (10%): sessoes que exigiam verificacao com pass
    agentes_com_verificacao = agentes.filter(gates_config__has_key="verificacao")
    sessoes_exigem = sessoes_tenant.filter(
        agent_template__in=agentes_com_verificacao, status="COMPLETED"
    )
    total_exigem = sessoes_exigem.count()
    if total_exigem == 0:
        valor = 1.0
    else:
        sessoes_pass = (
            VerificationResult.objects.filter(session__in=sessoes_exigem, status="pass")
            .values("session")
            .distinct()
            .count()
        )
        valor = sessoes_pass / total_exigem
    criterios.append(
        {
            "nome": "Precisao - Verificacao",
            "peso": 10,
            "valor": valor,
            "descricao": "Sessoes com verificacao configurada e resultado pass",
        }
    )

    # Calcular score final
    peso_total = sum(c["peso"] for c in criterios)
    score = sum(c["peso"] * c["valor"] for c in criterios) / peso_total * 100

    if score >= 90:
        classificacao = "CONFORME"
    elif score >= 70:
        classificacao = "PARCIALMENTE CONFORME"
    elif score >= 50:
        classificacao = "EM ADEQUACAO"
    else:
        classificacao = "NAO CONFORME"

    return {
        "score": round(score, 1),
        "classificacao": classificacao,
        "criterios": criterios,
    }


def _tool_requer_aprovacao(nome: str) -> bool:
    """Consulta o ToolBus para saber se a tool e mutavel (requer aprovacao)."""
    try:
        from ferramentas.toolbus import obter_ferramenta

        return obter_ferramenta(nome).requer_aprovacao
    except Exception:  # noqa: BLE001
        return False


def _pct_tools_mutaveis_supervisionadas(tenant) -> float:
    """% de chamadas a tools mutaveis cuja sessao teve aprovacao humana.

    Cobertura por sessao: uma sessao que chamou tools mutaveis e tem
    ApprovalRequest conta como supervisionada. Sem chamadas mutaveis,
    o criterio nao se aplica e retorna 1.0.
    """
    from ferramentas.models import ToolCallLog
    from interface_no_code.models import ApprovalRequest

    chamadas = ToolCallLog.objects.filter(
        session__agent_template__department__tenant=tenant
    ).values("session_id", "tool_name")

    sessoes_mutaveis = {
        str(c["session_id"]) for c in chamadas if _tool_requer_aprovacao(c["tool_name"])
    }
    if not sessoes_mutaveis:
        return 1.0

    sessoes_com_aprovacao = set(
        str(sid)
        for sid in ApprovalRequest.objects.filter(
            session__agent_template__department__tenant=tenant,
            session_id__in=sessoes_mutaveis,
        ).values_list("session_id", flat=True)
    )
    return len(sessoes_com_aprovacao) / len(sessoes_mutaveis)


@login_required
@requerir_supervisor
def dashboard_auditoria(request):
    """Dashboard principal de auditoria do tenant.

    Inclui: KPIs, ultimas sessoes com I/O, alertas de seguranca,
    gate decisions, consumo por agente, score de conformidade.
    """
    tenant = tenant_do(request)
    if tenant is None:
        if request.user.is_superuser:
            # Painel é por empresa e o super admin de plataforma não tem
            # tenant: em vez de 403 opaco, vai ao portal que navega empresas.
            return redirect("super_admin:portal")
        return render(request, "auditoria/erro.html", status=403)

    from a2a_hub.models import A2aDelegationLog
    from agente_runtime.models import AgentSession, CustoRecurso
    from auditoria.models import TransacaoFinanceira
    from ferramentas.models import ToolCallLog
    from interface_no_code.models import ApprovalRequest
    from mcp_hub.models import McpActivationLog
    from multi_tenant.models import ExecutionRequest
    from permissoes.models import SecurityEvent
    from skills.models import SkillAuditEvent

    # Filtros
    agente_id = request.GET.get("agente")
    departamento_id = request.GET.get("departamento")
    status_filtro = request.GET.get("status")
    dias = int(request.GET.get("dias", 30))
    inicio = timezone.now() - timezone.timedelta(days=dias)

    # Base queries
    sessoes = AgentSession.objects.filter(
        agent_template__department__tenant=tenant,
        created_at__gte=inicio,
    ).select_related("agent_template", "employee")

    if agente_id:
        sessoes = sessoes.filter(agent_template__id=agente_id)
    if departamento_id:
        sessoes = sessoes.filter(agent_template__department__id=departamento_id)
    if status_filtro:
        sessoes = sessoes.filter(status=status_filtro)

    # KPIs
    total_sessoes = sessoes.count()
    sessoes_concluidas = sessoes.filter(status="COMPLETED").count()
    sessoes_falha = sessoes.filter(status="FAILED").count()
    sessoes_ativas = sessoes.filter(status="RUNNING").count()
    aprovacoes_pendentes = (
        sessoes.filter(status="WAITING_FOR_APPROVAL").count()
        + ExecutionRequest.objects.filter(
            tenant=tenant,
            status="pending_policy",
            approval_required=True,
        ).count()
    )

    custo_total = sessoes.aggregate(total=Sum("accumulated_cost"))["total"] or 0

    # Ultimas sessoes com I/O
    from auditoria.models import SessionIO

    ultimas_sessoes = sessoes.order_by("-created_at")[:20]
    sessoes_com_io = []
    for s in ultimas_sessoes:
        io_input = (
            SessionIO.objects.filter(session=s, papel="input").order_by("-created_at").first()
        )
        io_output = (
            SessionIO.objects.filter(session=s, papel="output").order_by("-created_at").first()
        )
        terminal_motivo = (s.state_data or {}).get("terminal_motivo")
        sessoes_com_io.append(
            {
                "sessao": s,
                "input": io_input.conteudo[:200] if io_input else "-",
                "output": io_output.conteudo[:200] if io_output else "-",
                "terminal_motivo": terminal_motivo,
            }
        )

    # Alertas de seguranca (ultimos 30 dias)
    alertas = SecurityEvent.objects.filter(
        session__agent_template__department__tenant=tenant,
        created_at__gte=inicio,
        severity__in=["HIGH", "CRITICAL"],
    ).order_by("-created_at")[:20]

    # Gate decisions
    gates = list(
        ApprovalRequest.objects.filter(
            session__agent_template__department__tenant=tenant,
            decided_at__gte=inicio,
        ).order_by("-decided_at")[:20]
    )
    pending_execution_requests = []
    for pedido in ExecutionRequest.objects.filter(
        tenant=tenant,
        status="pending_policy",
        approval_required=True,
    ).order_by("-created_at")[:20]:
        pending_execution_requests.append(
            {
                "id": pedido.id,
                "action_description": f"{pedido.action} em {pedido.resource_scope.name}",
                "status": "PENDING",
                "get_status_display": "Pendente",
                "created_at": pedido.created_at,
                "session": type("ExecutionSessionProxy", (), {"id": "exec-pending"})(),
                "department_name": pedido.department.name,
                "resource_name": pedido.resource_scope.name,
                "risk_level": pedido.risk_level,
                "payload": pedido.payload,
            }
        )
        gates.append(
            type(
                "GateExecutionProxy",
                (),
                {
                    "action_description": f"{pedido.action} em {pedido.resource_scope.name}",
                    "status": "PENDING",
                    "get_status_display": lambda self, value="PENDING": {"PENDING": "Pendente"}.get(
                        value, value
                    ),
                    "created_at": pedido.created_at,
                    "session": type("ExecutionSessionProxy", (), {"id": "exec-pending"})(),
                    "proposed_payload": pedido.payload,
                },
            )()
        )
    gates = sorted(gates, key=lambda item: item.created_at or timezone.now(), reverse=True)[:20]

    # Consumo por agente
    custos = CustoRecurso.objects.filter(
        tenant=tenant,
        created_at__gte=inicio,
    )
    por_agente = list(
        custos.values("agent_template__name")
        .annotate(total=Sum("custo"), tokens=Sum("quantidade"), chamadas=Count("id"))
        .order_by("-total")[:10]
    )

    # Tools, MCP, A2A, Skills (contagem)
    total_tool_calls = ToolCallLog.objects.filter(
        session__agent_template__department__tenant=tenant,
        created_at__gte=inicio,
    ).count()
    total_mcp_ativacoes = McpActivationLog.objects.filter(
        employee__department__tenant=tenant,
        created_at__gte=inicio,
    ).count()
    total_a2a_delegacoes = A2aDelegationLog.objects.filter(
        employee__department__tenant=tenant,
        created_at__gte=inicio,
    ).count()
    total_skill_events = SkillAuditEvent.objects.filter(
        employee__department__tenant=tenant,
        created_at__gte=inicio,
    ).count()

    # Trilha financeira auditável (PL 2338 / aprovação humana de pagamentos)
    transacoes_financeiras = list(
        TransacaoFinanceira.objects.filter(
            tenant=tenant,
            created_at__gte=inicio,
        )
        .select_related("department", "aprovador")
        .order_by("-created_at")[:20]
    )

    # Score de conformidade
    conformidade = _calcular_score_conformidade(tenant)

    # Listas para filtros
    from agente_runtime.models import AgentTemplate
    from multi_tenant.models import Department

    agentes = AgentTemplate.objects.filter(department__tenant=tenant).order_by("name")
    departamentos = Department.objects.filter(tenant=tenant).order_by("name")

    return render(
        request,
        "auditoria/dashboard.html",
        {
            "tenant": tenant,
            "total_sessoes": total_sessoes,
            "sessoes_concluidas": sessoes_concluidas,
            "sessoes_falha": sessoes_falha,
            "sessoes_ativas": sessoes_ativas,
            "aprovacoes_pendentes": aprovacoes_pendentes,
            "custo_total": custo_total,
            "sessoes_com_io": sessoes_com_io,
            "alertas": alertas,
            "gates": gates,
            "pending_execution_requests": pending_execution_requests,
            "por_agente": por_agente,
            "total_tool_calls": total_tool_calls,
            "total_mcp_ativacoes": total_mcp_ativacoes,
            "total_a2a_delegacoes": total_a2a_delegacoes,
            "total_skill_events": total_skill_events,
            "transacoes_financeiras": transacoes_financeiras,
            "conformidade": conformidade,
            "agentes": agentes,
            "departamentos": departamentos,
            "dias": dias,
            "agente_filtro": agente_id or "",
            "departamento_filtro": departamento_id or "",
            "status_filtro": status_filtro or "",
        },
    )


@login_required
@requerir_supervisor
def sessao_timeline(request, session_id):
    """Timeline visual de uma sessao de agente.

    Mostra linha do tempo vertical com: input, LLM reasoning, tool calls,
    gate decisions, security events, output.
    """
    tenant = tenant_do(request)

    from agente_runtime.models import AgentSession

    sessao = get_object_or_404(
        AgentSession.objects.filter(agent_template__department__tenant=tenant),
        pk=session_id,
    )

    from agente_runtime.models import AgentTraceEvent, CustoRecurso
    from auditoria.models import SessionIO
    from contexto.models import CompactionEvent
    from ferramentas.models import ToolCallLog
    from interface_no_code.models import ApprovalRequest
    from permissoes.models import SecurityEvent
    from verificacao.models import VerificationResult

    # Montar timeline unificada
    timeline = []

    # Inputs/Outputs do SessionIO
    for io in SessionIO.objects.filter(session=sessao).order_by("turno", "created_at"):
        timeline.append(
            {
                "tipo": io.papel,
                "turno": io.turno,
                "titulo": dict(SessionIO.PAPEL_CHOICES).get(io.papel, io.papel),
                "conteudo": io.conteudo,
                "metadata": io.metadata,
                "created_at": io.created_at,
                "icone": {
                    "input": "person",
                    "output": "smart_toy",
                    "intermediate": "psychology",
                    "gate_input": "gavel",
                    "gate_output": "check_circle",
                }.get(io.papel, "circle"),
                "cor": {
                    "input": "primary",
                    "output": "success-vibrant",
                    "intermediate": "secondary",
                    "gate_input": "warning-amber",
                    "gate_output": "warning-amber",
                }.get(io.papel, "outline"),
            }
        )

    # Trace events
    for evt in AgentTraceEvent.objects.filter(session=sessao).order_by("turn", "created_at"):
        timeline.append(
            {
                "tipo": f"trace_{evt.tipo}",
                "turno": evt.turn,
                "titulo": f"{evt.get_tipo_display()} - {evt.no or ''}",
                "conteudo": json.dumps(evt.detalhe, ensure_ascii=False, indent=2)
                if evt.detalhe
                else "-",
                "custo": float(evt.custo),
                "duracao_ms": evt.duracao_ms,
                "created_at": evt.created_at,
                "icone": {
                    "llm": "psychology",
                    "tool": "build",
                    "mcp": "extension",
                    "gate": "gavel",
                    "aprovacao": "gavel",
                    "verificacao": "verified",
                }.get(evt.tipo, "circle"),
                "cor": {
                    "llm": "primary",
                    "tool": "success-vibrant",
                    "mcp": "secondary",
                    "gate": "warning-amber",
                    "aprovacao": "warning-amber",
                    "verificacao": "success-vibrant",
                }.get(evt.tipo, "outline"),
            }
        )

    # Tool calls
    for tc in ToolCallLog.objects.filter(session=sessao).order_by("created_at"):
        timeline.append(
            {
                "tipo": "tool_call",
                "turno": 0,
                "titulo": f"Tool: {tc.tool_name}",
                "conteudo": tc.result_summary or "-",
                "metadata": {"args": tc.args, "status": tc.status},
                "duracao_ms": tc.duration_ms,
                "created_at": tc.created_at,
                "icone": "build",
                "cor": "success-vibrant" if tc.status == "done" else "danger-bold",
            }
        )

    # Security events
    for se in SecurityEvent.objects.filter(session=sessao).order_by("created_at"):
        timeline.append(
            {
                "tipo": "security",
                "turno": 0,
                "titulo": f"Seguranca: {se.get_event_type_display()}",
                "conteudo": se.reason,
                "metadata": {"severity": se.severity, "action": se.action},
                "created_at": se.created_at,
                "icone": "shield",
                "cor": "danger-bold" if se.severity in ["HIGH", "CRITICAL"] else "warning-amber",
            }
        )

    # Approvals
    for ap in ApprovalRequest.objects.filter(session=sessao).order_by("decided_at"):
        timeline.append(
            {
                "tipo": "approval",
                "turno": 0,
                "titulo": f"Aprovacao: {ap.action_description}",
                "conteudo": f"Status: {ap.get_status_display()}",
                "metadata": {"proposed": ap.proposed_payload, "edited": ap.edited_payload},
                "created_at": ap.created_at,
                "icone": "gavel",
                "cor": {
                    "PENDING": "warning-amber",
                    "APPROVED": "success-vibrant",
                    "REJECTED": "danger-bold",
                    "EDITED": "secondary",
                }.get(ap.status, "outline"),
            }
        )

    # Verifications
    for vr in VerificationResult.objects.filter(session=sessao).order_by("turn"):
        timeline.append(
            {
                "tipo": "verification",
                "turno": vr.turn,
                "titulo": f"Verificacao: {vr.artifact_type}",
                "conteudo": f"Status: {vr.status} | Ciclos: {vr.correction_cycles}",
                "metadata": vr.details,
                "created_at": vr.created_at,
                "icone": "verified" if vr.status == "pass" else "error",
                "cor": "success-vibrant" if vr.status == "pass" else "danger-bold",
            }
        )

    # Compactions
    for ce in CompactionEvent.objects.filter(session=sessao).order_by("created_at"):
        timeline.append(
            {
                "tipo": "compaction",
                "turno": 0,
                "titulo": f"Compaction: {ce.get_level_display()}",
                "conteudo": ce.reason,
                "metadata": {"tokens_saved": ce.tokens_saved},
                "created_at": ce.created_at,
                "icone": "compress",
                "cor": "secondary",
            }
        )

    # Ordenar por created_at
    timeline.sort(key=lambda x: x["created_at"])

    # Custo total da sessao
    custo_total = (
        CustoRecurso.objects.filter(session=sessao).aggregate(total=Sum("custo"))["total"] or 0
    )
    terminal_motivo = (sessao.state_data or {}).get("terminal_motivo")

    return render(
        request,
        "auditoria/sessao_timeline.html",
        {
            "sessao": sessao,
            "timeline": timeline,
            "custo_total": custo_total,
            "terminal_motivo": terminal_motivo,
        },
    )


@login_required
@requerir_supervisor
def sessao_grafo(request, session_id):
    """Visao em grafo de uma sessao de agente.

    Usa vis.js network para mostrar nos e arestas do fluxo de execucao.
    """
    tenant = tenant_do(request)

    from agente_runtime.models import AgentSession

    sessao = get_object_or_404(
        AgentSession.objects.filter(agent_template__department__tenant=tenant),
        pk=session_id,
    )

    from agente_runtime.models import AgentTraceEvent
    from auditoria.models import SessionIO
    from ferramentas.models import ToolCallLog
    from permissoes.models import SecurityEvent

    # Montar nos e arestas para vis.js
    nos = []
    arestas = []

    # Input node
    io_input = SessionIO.objects.filter(session=sessao, papel="input").first()
    if io_input:
        nos.append(
            {
                "id": "input",
                "label": "Input\nUsuario",
                "group": "input",
                "title": io_input.conteudo[:200],
            }
        )

    # Trace event nodes
    prev_node_id = "input"
    for evt in AgentTraceEvent.objects.filter(session=sessao).order_by("turn", "created_at"):
        node_id = f"evt_{evt.id}"
        nos.append(
            {
                "id": node_id,
                "label": f"{evt.get_tipo_display()}\nT{evt.turn}",
                "group": evt.tipo,
                "title": f"No: {evt.no}\nCusto: ${evt.custo}\nDuracao: {evt.duracao_ms}ms",
            }
        )
        arestas.append({"from": prev_node_id, "to": node_id})
        prev_node_id = node_id

    # Output node
    io_output = SessionIO.objects.filter(session=sessao, papel="output").first()
    if io_output:
        nos.append(
            {
                "id": "output",
                "label": "Output\nAgente",
                "group": "output",
                "title": io_output.conteudo[:200],
            }
        )
    if io_output and prev_node_id:
        arestas.append({"from": prev_node_id, "to": "output"})

    # Tool call nodes
    for tc in ToolCallLog.objects.filter(session=sessao).order_by("created_at"):
        node_id = f"tc_{tc.id}"
        nos.append(
            {
                "id": node_id,
                "label": f"Tool:\n{tc.tool_name}",
                "group": "tool",
                "title": f"Status: {tc.status}\nDuracao: {tc.duration_ms}ms",
            }
        )

    # Security event nodes
    for se in SecurityEvent.objects.filter(session=sessao).order_by("created_at"):
        node_id = f"se_{se.id}"
        nos.append(
            {
                "id": node_id,
                "label": f"Alerta:\n{se.get_event_type_display()[:20]}",
                "group": "security",
                "title": f"Severidade: {se.severity}\n{se.reason}",
            }
        )

    # Output node
    io_output = SessionIO.objects.filter(session=sessao, papel="output").first()
    if io_output:
        nos.append(
            {
                "id": "output",
                "label": "Output\nAgente",
                "group": "output",
                "title": io_output.conteudo[:200],
            }
        )

    return render(
        request,
        "auditoria/sessao_grafo.html",
        {
            "sessao": sessao,
            # Item 28: objetos, serializados no template por json_script
            # (escapa </script> e af) em vez de |safe dentro de <script>.
            "nos": nos,
            "arestas": arestas,
        },
    )


@login_required
@requerir_supervisor
def relatorio_custos(request):
    """Relatorio detalhado de custos por agente, modelo e periodo."""
    tenant = tenant_do(request)
    if tenant is None:
        return render(request, "auditoria/erro.html", status=403)

    from agente_runtime.models import CustoRecurso

    dias = int(request.GET.get("dias", 30))
    inicio = timezone.now() - timezone.timedelta(days=dias)

    custos = CustoRecurso.objects.filter(
        tenant_id=str(tenant.id),
        created_at__gte=inicio,
    ).select_related("agent_template")

    por_agente = (
        custos.values(
            "agent_template__id",
            "agent_template__name",
        )
        .annotate(
            total_custo=Sum("custo"),
            total_tokens=Sum("quantidade"),
            total_chamadas=Count("id"),
        )
        .order_by("-total_custo")
    )

    por_modelo = (
        custos.values("provedor", "modelo")
        .annotate(
            total_custo=Sum("custo"),
            total_tokens=Sum("quantidade"),
            total_chamadas=Count("id"),
        )
        .order_by("-total_custo")
    )

    return render(
        request,
        "auditoria/relatorio_custos.html",
        {
            "tenant": tenant,
            "por_agente": por_agente,
            "por_modelo": por_modelo,
            "dias": dias,
        },
    )


@requerir_auditoria
@require_http_methods(["GET"])
def exportar_csv(request):
    """Exporta custos como CSV (requer permissao de auditoria)."""
    tenant = tenant_do(request)
    if tenant is None:
        return JsonResponse({"error": "Tenant nao resolvido"}, status=403)

    from agente_runtime.models import CustoRecurso

    dias = int(request.GET.get("dias", 30))
    inicio = timezone.now() - timezone.timedelta(days=dias)

    custos = CustoRecurso.objects.filter(
        tenant_id=str(tenant.id),
        created_at__gte=inicio,
    ).select_related("agent_template")

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="auditoria_{dias}d.csv"'

    writer = csv.writer(response)
    writer.writerow(
        [
            "Data",
            "Agente",
            "Recurso",
            "Proveedor",
            "Modelo",
            "Quantidade",
            "Unidade",
            "Custo (USD)",
        ]
    )

    for c in custos:
        writer.writerow(
            [
                c.created_at.strftime("%Y-%m-%d %H:%M"),
                c.agent_template.name if c.agent_template else "-",
                c.recurso,
                c.provedor,
                c.modelo,
                c.quantidade,
                c.unidade,
                f"{c.custo:.6f}",
            ]
        )

    return response


@requerir_auditoria
@require_http_methods(["GET"])
def exportar_json(request):
    """Exporta custos como JSON (requer permissao de auditoria)."""
    tenant = tenant_do(request)
    if tenant is None:
        return JsonResponse({"error": "Tenant nao resolvido"}, status=403)

    from agente_runtime.models import CustoRecurso

    dias = int(request.GET.get("dias", 30))
    inicio = timezone.now() - timezone.timedelta(days=dias)

    custos = (
        CustoRecurso.objects.filter(
            tenant_id=str(tenant.id),
            created_at__gte=inicio,
        )
        .select_related("agent_template")
        .values(
            "created_at",
            "agent_template__name",
            "recurso",
            "provedor",
            "modelo",
            "quantidade",
            "unidade",
            "custo",
        )
    )

    data = list(custos)
    for item in data:
        item["created_at"] = item["created_at"].isoformat()

    return JsonResponse({"custos": data, "dias": dias})
