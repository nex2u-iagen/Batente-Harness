# TRACE: 008-alta-coesao-baixo-acoplamento | `relatorio_sessao` | sha256:768a6554
"""Views de relatório de sessão.

Este módulo contém a view de relatório final da sessão com rastreio, passos, custo e decisões.
Responsabilidade: Relatório detalhado de sessão com passos, trace, custos.
"""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render

from agente_runtime.models import AgentSession, SessionArtifact
from ferramentas.caminhos import raiz_sandbox
from interface_no_code.permissoes_ui import departments_no_escopo, employee_atual

_DETALHE_LABELS = {
    "prompt": "Prompt",
    "resposta": "Resposta",
    "duracao_ms": "Duração (ms)",
    "raciocinio": "Raciocínio",
    "total_tokens": "Tokens totais",
    "prompt_tokens": "Tokens prompt",
    "completion_tokens": "Tokens resposta",
    "args": "Argumentos",
    "status": "Status",
    "categoria": "Categoria",
    "ferramenta": "Ferramenta",
    "tool_name": "Ferramenta",
    "is_harness": "Harness",
    "erro": "Erro",
    "motivo": "Motivo",
    "model": "Modelo",
    "provider": "Provedor",
    "custo": "Custo",
    "resultado": "Resultado",
    "result": "Resultado",
}


def _formatar_detalhe(detalhe):
    """Converte detalhe (dict/json/str) em itens legíveis para o template."""
    if detalhe is None:
        return []
    if isinstance(detalhe, str):
        texto = detalhe.strip()
        if not texto:
            return []
        try:
            detalhe = json.loads(texto)
        except Exception:  # noqa: BLE001
            return [{"label": "Detalhe", "value": texto, "long": len(texto) > 160}]
    if not isinstance(detalhe, dict):
        return [
            {"label": "Detalhe", "value": str(detalhe), "long": len(str(detalhe)) > 160}
        ]
    itens = []
    for chave, valor in detalhe.items():
        if valor is None or valor == "" or valor == [] or valor == {}:
            continue
        label = _DETALHE_LABELS.get(chave, chave.replace("_", " ").capitalize())
        if isinstance(valor, (dict, list)):
            valor_txt = json.dumps(valor, ensure_ascii=False, indent=2)
        else:
            valor_txt = str(valor)
        itens.append(
            {
                "label": label,
                "value": valor_txt,
                "long": len(valor_txt) > 160 or "\n" in valor_txt,
            }
        )
    return itens


@login_required
def relatorio_sessao(request, session_id):
    """Relatório final da sessão (rastreio, passos, custo, decisões).

    Sessão de funcionário: só o dono (mesmo tenant).
    Sessão de sistema (agendamento): department do agente no escopo
    do usuário (matriz/filial/departamento via T115).
    """
    tenant = getattr(request, "tenant", None)
    employee = employee_atual(request)
    if tenant is None or employee is None:
        return HttpResponseForbidden("Acesso negado.")
    sessao = get_object_or_404(
        AgentSession.objects.select_related(
            "employee__department__tenant",
            "agent_template__department__tenant",
        ),
        pk=session_id,
    )
    if sessao.employee_id is not None:
        permitido = (
            sessao.employee_id == employee.id
            and sessao.employee.department.tenant_id == tenant.id
        )
    else:
        depto_sessao = sessao.agent_template.department
        permitido = (
            depto_sessao is not None
            and depto_sessao.tenant_id == tenant.id
            and depto_sessao in departments_no_escopo(employee)
        )
    if not permitido:
        return HttpResponseForbidden("Acesso negado.")

    trace = []
    for evento in sessao.trace_events.all().order_by("turn", "created_at"):
        trace.append(
            {
                "turn": evento.turn,
                "tipo": evento.get_tipo_display(),
                "no": evento.no or "—",
                "custo": evento.custo,
                "duracao_ms": evento.duracao_ms,
                "detalhe_itens": _formatar_detalhe(evento.detalhe),
            }
        )

    steps = []
    for passo in sessao.steps.all():
        steps.append(
            {
                "turn": passo.turn,
                "action": getattr(passo, "action", "") or "—",
                "tool": getattr(passo, "tool", "") or "—",
                "status": getattr(passo, "status", "") or "—",
                "cost": getattr(passo, "cost", 0),
            }
        )
    if not steps:
        for evento in sessao.trace_events.all().order_by("turn", "created_at"):
            detalhe = evento.detalhe if isinstance(evento.detalhe, dict) else {}
            ferramenta = detalhe.get("ferramenta") or detalhe.get("tool_name") or ""
            status = detalhe.get("status") or detalhe.get("result") or "ok"
            steps.append(
                {
                    "turn": evento.turn,
                    "action": evento.get_tipo_display(),
                    "tool": ferramenta or (evento.no or "—"),
                    "status": status,
                    "cost": evento.custo,
                }
            )

    return render(
        request,
        "interface_no_code/relatorio_sessao.html",
        {
            "sessao": sessao,
            "steps": steps,
            "trace": trace,
            "custos": sessao.custos_recurso.all(),
            "artifacts": sessao.artifacts.all(),
        },
    )


@login_required
def download_artefato_sessao(request, session_id, artifact_id):
    """Download seguro de artefato gerado em uma sessão (escopo tenant/sessão)."""
    tenant = getattr(request, "tenant", None)
    employee = employee_atual(request)
    if tenant is None or employee is None:
        return HttpResponseForbidden("Acesso negado.")

    sessao = get_object_or_404(
        AgentSession.objects.select_related(
            "employee__department__tenant",
            "agent_template__department__tenant",
        ),
        pk=session_id,
    )
    if sessao.employee_id is not None:
        permitido = (
            sessao.employee_id == employee.id
            and sessao.employee.department.tenant_id == tenant.id
        )
    else:
        depto_sessao = sessao.agent_template.department
        permitido = (
            depto_sessao is not None
            and depto_sessao.tenant_id == tenant.id
            and depto_sessao in departments_no_escopo(employee)
        )
    if not permitido:
        return HttpResponseForbidden("Acesso negado.")

    artefato = get_object_or_404(
        SessionArtifact, pk=artifact_id, session=sessao, tenant=tenant
    )
    caminho = Path(artefato.caminho_absoluto).resolve()
    raiz = raiz_sandbox(str(tenant.id)).resolve()
    # Permite também subdir por department
    dept_id = (
        str(sessao.agent_template.department_id)
        if sessao.agent_template.department_id
        else ""
    )
    raiz_depto = (raiz / dept_id).resolve() if dept_id else raiz
    if not (caminho.is_relative_to(raiz) or caminho.is_relative_to(raiz_depto)):
        return HttpResponseForbidden("Arquivo fora da sandbox.")
    if not caminho.exists() or not caminho.is_file():
        raise Http404("Arquivo não encontrado.")

    mime = (
        artefato.mime_type
        or mimetypes.guess_type(caminho.name)[0]
        or "application/octet-stream"
    )
    resp = FileResponse(caminho.open("rb"), content_type=mime)
    resp["Content-Disposition"] = f'attachment; filename="{artefato.nome_arquivo}"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
