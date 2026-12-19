# TRACE: 008-alta-coesao-baixo-acoplamento | `inbox_aprovacao`, `decidir_aprovacao` | sha256:6cfacdf7
"""Views de inbox de aprovações e decisões.

Este módulo contém views para o inbox de aprovações: listagem, aprovação, rejeição e edição.
Responsabilidade: Inbox de aprovações, decisões de aprovação/rejeição/edição.
"""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from agente_runtime.models import AgentSession
from agente_runtime.tasks import retomar_sessao
from interface_no_code.inbox import InboxDeAprovacao, PedidoNaoPendente
from interface_no_code.models import ApprovalRequest
from multi_tenant.models import ExecutionRequest
from multi_tenant.services import ExecutionBroker

logger = logging.getLogger(__name__)


def _agendar_retomada(session_id, decisao: dict) -> None:
    """Agenda a retomada da mesma sessão congelada (T121) após commit."""
    if not session_id:
        return

    def _agendar() -> None:
        sessao = AgentSession.objects.filter(pk=session_id, status="WAITING_FOR_APPROVAL").first()
        if sessao is None:
            logger.info(
                "Retomada ignorada: sessao %s nao aguardando aprovacao.", str(session_id)[:8]
            )
            return
        retomar_sessao.delay(str(session_id), decisao)

    transaction.on_commit(_agendar)


def _payload_editado_de(request) -> tuple[dict | None, str]:
    """Lê ``novo_payload`` do POST e devolve ``(payload, erro)``."""
    novo_payload = request.POST.get("novo_payload")
    if not novo_payload:
        return None, ""
    try:
        payload_parsed = json.loads(novo_payload)
    except json.JSONDecodeError:
        return None, "Payload editado não é um JSON válido."
    if not isinstance(payload_parsed, dict):
        return None, "Payload editado precisa ser um objeto JSON."
    return payload_parsed, ""


def _validar_confirmacao_financeira(
    request, execution_request, payload_editado: dict | None = None
) -> bool:
    """Exige confirmação explícita de destinatário e valor em pedido financeiro.

    Quando há payload editado, valida o **novo** payload (não o antigo): o
    humano precisa confirmar exatamente quem recebe e quanto antes de aprovar.

    Retorna ``True`` quando não é financeiro ou quando a confirmação é válida;
    caso contrário registra a mensagem de erro e devolve ``False``.
    """
    payload_original = (
        execution_request.payload if isinstance(execution_request.payload, dict) else {}
    )
    era_financeiro = isinstance(payload_original.get("financeiro"), dict)
    payload = payload_editado if isinstance(payload_editado, dict) else payload_original
    dados_financeiros = payload.get("financeiro")
    if not era_financeiro and not isinstance(dados_financeiros, dict):
        return True
    if era_financeiro and not isinstance(dados_financeiros, dict):
        messages.error(
            request,
            "Não é possível aprovar: os dados financeiros do pedido foram removidos.",
        )
        return False
    from auditoria.services.financeiro import validar_payload_financeiro

    ok, motivo = validar_payload_financeiro(payload)
    if not ok:
        messages.error(request, f"Não é possível aprovar: {motivo}")
        return False
    confirmado = str(request.POST.get("confirmar_financeiro") or "").strip().lower()
    if confirmado not in {"1", "sim", "true", "on"}:
        messages.error(
            request,
            "Confirme explicitamente que revisou o destinatário e o valor da "
            "movimentação financeira antes de aprovar.",
        )
        return False
    return True


@login_required
def inbox_aprovacao(request):
    """Inbox de pedidos de aprovação pendentes do funcionário."""
    employee = getattr(request.user, "employee", None)
    if employee is None:
        return render(request, "interface_no_code/inbox.html", {"pendentes": []})

    tenant = employee.get_tenant()
    pedidos_execucao = ExecutionRequest.objects.filter(
        tenant=tenant,
        department=employee.department,
        status="pending_policy",
        approval_required=True,
    ).order_by("-created_at")

    pendentes = []
    for pedido in pedidos_execucao:
        pendentes.append(
            SimpleNamespace(
                id=pedido.id,
                action_description=f"{pedido.action} em {pedido.resource_scope.name}",
                proposed_payload=pedido.payload,
                status=pedido.status,
                risk_level=pedido.risk_level,
                created_at=pedido.created_at,
                action=pedido.action,
                resource_scope=pedido.resource_scope,
                payload=pedido.payload,
                session_id=pedido.session_id,
                source="execution_request",
            )
        )

    for pedido in InboxDeAprovacao.pendentes_do_funcionario(employee.id):
        if not getattr(pedido, "risk_level", None):
            pedido.risk_level = "medium"
        if not getattr(pedido, "payload", None):
            pedido.payload = getattr(pedido, "proposed_payload", {})
        pendentes.append(pedido)

    ordem_risco = {
        "critical": 0,
        "critico": 0,
        "high": 1,
        "alto": 1,
        "medium": 2,
        "medio": 2,
        "low": 3,
        "baixo": 3,
    }
    pendentes.sort(
        key=lambda p: (
            ordem_risco.get(str(getattr(p, "risk_level", "medium")).lower(), 2),
            getattr(p, "created_at", None) or 0,
        )
    )
    return render(request, "interface_no_code/inbox.html", {"pendentes": pendentes})


@login_required
@require_http_methods(["POST"])
def decidir_aprovacao(request, request_id, acao):
    """Executa Aprovar/Editar/Rejeitar no pedido e retoma a sessão original."""
    employee = getattr(request.user, "employee", None)
    tenant = getattr(request, "tenant", None)
    if employee is None or tenant is None:
        return render(request, "interface_no_code/erro_tenant.html", status=403)

    execution_request = ExecutionRequest.objects.filter(
        pk=request_id,
        tenant=tenant,
        department=employee.department,
    ).first()
    if execution_request is not None:
        # T125: pedido já decidido não redecide; só agenda retomada se a
        # sessão ainda estiver congelada (double-click / retry do form).
        if execution_request.status not in {"pending_policy", "approved"}:
            logger.info(
                "Decisao ignorada (T125): request %s status=%s",
                request_id,
                execution_request.status,
            )
            _agendar_retomada(
                execution_request.session_id,
                {
                    "aprovado": execution_request.status == "approved",
                    "motivo": "Pedido já decidido.",
                    "session_id": str(execution_request.session_id)
                    if execution_request.session_id
                    else None,
                },
            )
            return redirect("interface_no_code:inbox_aprovacao")
        if execution_request.status == "approved" and acao != "editar":
            _agendar_retomada(
                execution_request.session_id,
                {
                    "aprovado": True,
                    "motivo": request.POST.get("feedback", "") or "Aprovado (reenvio).",
                    "session_id": str(execution_request.session_id)
                    if execution_request.session_id
                    else None,
                },
            )
            return redirect("interface_no_code:inbox_aprovacao")

        payload_parsed = None
        if acao == "editar":
            payload_parsed, erro_payload = _payload_editado_de(request)
            if erro_payload:
                messages.error(request, erro_payload)
                return redirect("interface_no_code:inbox_aprovacao")

        if acao in {"aprovar", "editar"} and not _validar_confirmacao_financeira(
            request, execution_request, payload_parsed
        ):
            return redirect("interface_no_code:inbox_aprovacao")

        feedback = request.POST.get("feedback", "")
        broker = ExecutionBroker()
        payload_editado = None
        if acao == "aprovar":
            resultado = broker.approve_request(
                execution_request_id=str(execution_request.id),
                approver=request.user,
                approved=True,
                reason=feedback or "Aprovado pelo supervisor no inbox.",
            )
        elif acao == "rejeitar":
            resultado = broker.approve_request(
                execution_request_id=str(execution_request.id),
                approver=request.user,
                approved=False,
                reason=feedback or "Rejeitado pelo supervisor no inbox.",
            )
        elif acao == "editar":
            # O broker valida o payload que o humano está aprovando; por isso
            # o payload editado é gravado ANTES da decisão (e restaurado se a
            # decisão não for aprovada).
            payload_anterior = execution_request.payload
            if payload_parsed is not None:
                execution_request.payload = payload_parsed
                execution_request.save(update_fields=["payload"])
            resultado = broker.approve_request(
                execution_request_id=str(execution_request.id),
                approver=request.user,
                approved=True,
                reason=feedback or "Payload ajustado e aprovado pelo supervisor.",
            )
            if (
                resultado.get("status") != "approved" or resultado.get("idempotent")
            ) and payload_parsed is not None:
                # Negado, proibido ou pedido já decidido: o payload editado não
                # pode sobreviver a uma decisão que não o aprovou.
                execution_request.payload = payload_anterior
                execution_request.save(update_fields=["payload"])
            elif (
                resultado.get("status") == "approved"
                and payload_parsed is not None
                and not resultado.get("idempotent")
            ):
                payload_editado = payload_parsed
        else:
            return redirect("interface_no_code:inbox_aprovacao")

        # T121: agenda retomada da MESMA sessão que originou o pedido
        decisao = {
            "aprovado": resultado.get("status") == "approved",
            "motivo": feedback or resultado.get("reason") or "",
            "session_id": str(execution_request.session_id)
            if execution_request.session_id
            else None,
        }
        if payload_editado is not None:
            decisao["edited_payload"] = payload_editado
        _agendar_retomada(execution_request.session_id, decisao)
        return redirect("interface_no_code:inbox_aprovacao")

    if ApprovalRequest.objects.filter(pk=request_id, employee=employee).first() is None:
        return redirect("interface_no_code:inbox_aprovacao")

    inbox = InboxDeAprovacao()
    try:
        if acao == "aprovar":
            inbox.aprovar(request_id)
        elif acao == "rejeitar":
            inbox.rejeitar(request_id, request.POST.get("feedback", ""))
        elif acao == "editar":
            inbox.editar(request_id, {"novo_payload": request.POST.get("novo_payload", "")})
    except PedidoNaoPendente:
        logger.warning("Tentativa de decidir pedido já decidido: %s", request_id)
    return redirect("interface_no_code:inbox_aprovacao")
