# TRACE: 008-alta-coesao-baixo-acoplamento | `chat_agente`, `nova_sessao`, `retry_sessao`, `encerrar_sessao`, `chat_status_ajax` | sha256:f842cc5c
"""Views de chat com agentes.

Este módulo contém views para o chat com agentes: criação de sessões,
envio de mensagens, retry, encerramento e status via AJAX.
Responsabilidade: Interface de chat, gerenciamento de sessões, anexos.
"""

from __future__ import annotations

import logging
import re

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from agente_runtime.grafo.seguranca_input import validar_input_completo
from agente_runtime.models import AgentSession
from agente_runtime.tasks import executar_sessao
from billing_byok.models import TenantByokConfig, TenantModelConfig
from interface_no_code.permissoes_ui import scoped_templates

logger = logging.getLogger(__name__)


def _sessao_do_usuario(request, session_id, tenant):
    """Retorna a sessão somente se pertencer ao employee e tenant atuais."""
    return get_object_or_404(
        AgentSession.objects.select_related(
            "employee__department__tenant",
            "agent_template__department__tenant",
        ),
        pk=session_id,
        employee=request.user.employee,
        employee__department__tenant=tenant,
        agent_template__department__tenant=tenant,
    )


@login_required
@require_http_methods(["GET", "POST"])
def chat_agente(request, session_id=None):
    """Página de chat do funcionário com o agente."""

    tenant = getattr(request, "tenant", None)
    if tenant is None:
        return render(request, "interface_no_code/erro_tenant.html", status=403)

    if request.method == "POST" and session_id:
        _sessao_do_usuario(request, session_id, tenant)
        mensagem = request.POST.get("mensagem", "").strip()
        anexos = request.FILES.getlist("anexos")

        # ── Guardrails de input: prompt injection + anexos maliciosos ──
        lista_anexos = [(a.name, a.size, a.content_type) for a in anexos]
        validacao = validar_input_completo(mensagem, lista_anexos)
        if not validacao.valido:
            from django.contrib import messages as dj_messages

            for motivo in validacao.motivos:
                dj_messages.error(request, motivo)
            return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)

        # Texto do usuário já sanitizado (tentativas de injeção marcadas).
        mensagem_segura = validacao.texto_limpo

        # Processar anexos apenas se seguros.
        nomes_anexos_seguros = set(validacao.anexos_seguros)
        partes = []
        if mensagem_segura:
            partes.append(mensagem_segura)
        for anexo in anexos:
            if anexo.name not in nomes_anexos_seguros:
                # Anexo rejeitado pelos guardrails — não processa.
                logger.warning("Anexo rejeitado por guardrails de input: %s", anexo.name)
                continue
            tmp_path = None
            try:
                import tempfile
                from pathlib import Path

                from rag.leitura import ler_arquivo

                with tempfile.NamedTemporaryFile(
                    delete=False, suffix=Path(anexo.name).suffix
                ) as tmp:
                    for chunk in anexo.chunks():
                        tmp.write(chunk)
                    tmp_path = tmp.name
                conteudo = ler_arquivo(tmp_path)
                # Guardrail adicional no conteúdo extraído do arquivo.
                from agente_runtime.grafo.seguranca_input import (
                    validar_conteudo_arquivo_extraido,
                )

                seguro_arquivo, motivos_arquivo, conteudo_limpo = validar_conteudo_arquivo_extraido(
                    conteudo
                )
                if not seguro_arquivo:
                    logger.warning(
                        "Conteúdo de arquivo bloqueado por guardrails: %s | %s",
                        anexo.name,
                        motivos_arquivo,
                    )
                    partes.append(
                        f"[Arquivo: {anexo.name}] (conteúdo bloqueado por políticas de segurança)"
                    )
                    continue
                # O conteúdo do anexo é dado não confiável: entra no prompt
                # dentro do envelope de isolamento (mesmo tratamento de RAG,
                # memória e tools — issues #20/#21).
                from agente_runtime.grafo.isolar_conteudo import delimitar_conteudo_nao_confiavel

                # Sanitiza o rotulo de origem (nome do arquivo eh controlado pelo
                # usuario e pode conter caracteres que quebram o envelope).
                origem_segura = re.sub(r"[^a-z0-9_-]", "", f"anexo {anexo.name}".lower()) or "anexo"

                partes.append(
                    delimitar_conteudo_nao_confiavel(
                        f"[Arquivo: {anexo.name}]\n{conteudo_limpo[:8000]}",
                        origem_segura,
                        limite=8500,
                    )
                )
            except Exception:
                partes.append(f"[Arquivo: {anexo.name}] (falha ao ler)")
            finally:
                # Sempre remove o temporário, inclusive quando a leitura ou o
                # guardrail de conteúdo falha (antes o arquivo vazava).
                if tmp_path:
                    from pathlib import Path as _Path

                    _Path(tmp_path).unlink(missing_ok=True)

        mensagem_composta = "\n\n".join(partes) if partes else ""
        if mensagem_composta:
            # T160: sessão concluída/falhou — reabre (CAS) para a nova
            # mensagem continuar a mesma sessão; no-op quando já roda.
            from agente_runtime.services.estado_sessao import reabrir_para_continuacao

            reabrir_para_continuacao(session_id)
            sid = str(session_id)
            transaction.on_commit(lambda: executar_sessao.delay(sid, mensagem_composta))

            # ── T031: Captura de correções do usuário (👍/👎) ──
            # Detecta correções explícitas no texto do usuário para armazenar
            # como nota semântica na camada 3 da memória agêntica.
            try:
                from memoria_agentica.services.fachada import MemoriaService

                contexto_memoria = {
                    "tenant_id": str(tenant.id) if tenant else "",
                    "department_id": str(request.user.employee.department_id)
                    if request.user.employee and request.user.employee.department_id
                    else "",
                    "agente_id": str(request.user.employee.agent_template_id)
                    if request.user.employee and hasattr(request.user.employee, "agent_template_id")
                    else "",
                    "usuario_id": str(request.user.id) if request.user.is_authenticated else "",
                    "sessao_id": str(session_id),
                    "query": mensagem_composta,
                }
                servico_memoria = MemoriaService(contexto=contexto_memoria)

                # Detecta palavras-chave de correção
                padroes_correcao = [
                    "nao e",
                    "não é",
                    "deveria ser",
                    "corrija",
                    "correção",
                    "inclua",
                    "adicione",
                    "mude para",
                    "altere para",
                    "esqueca",
                    "esqueça",
                    "remova",
                    "apague",
                ]
                mensagem_lower = mensagem_composta.lower()
                eh_correcao = any(p in mensagem_lower for p in padroes_correcao)

                if eh_correcao and len(mensagem_composta) > 10:
                    servico_memoria.armazenar_nota(
                        nota={
                            "conteudo": mensagem_composta[:2000],
                            "tipo": "correcao",
                            "confianca": 0.7,
                            "tags": ["correcao_usuario", "chat"],
                            "fonte": "correcao_usuario",
                            "metadados": {
                                "sessao_id": str(session_id),
                                "mensagem_original": mensagem_composta[:500],
                            },
                        },
                    )
            except Exception:  # noqa: BLE001
                logger.debug("Falha ao capturar correção do usuário na sessão %s", session_id)
        return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)

    agentes = (
        scoped_templates(request)
        .filter(
            life_status__in=["PRONTO", "ATIVO"],
        )
        .order_by("name")
    )
    sessions = AgentSession.objects.filter(
        employee__department__tenant=tenant, employee=request.user.employee
    ).order_by("-created_at")
    # Sessão de outro employee/tenant precisa ser 404 como no POST: ignorar a URL
    # e responder 200 com o chat vazio mascara erro de autorização (T193).
    active = _sessao_do_usuario(request, session_id, tenant) if session_id else None
    config = TenantByokConfig.objects.filter(tenant=tenant).first()
    # Modelos completos: ativos e com chave de API configurada (disponíveis ao usuário).
    modelos_completos = TenantModelConfig.objects.filter(tenant=tenant, is_active=True).filter(
        Q(api_key_vault_ref__gt="") | Q(api_key_cifrada__gt="")
    )
    tem_modelo = modelos_completos.exists()
    # Pré-carrega o modelo padrão das settings quando o tenant não configurou
    # nenhum TenantModelConfig completo. Assim um usuário iniciante consegue
    # usar o chat imediatamente após o setup (HARNESS_DEFAULT_PROVIDER/MODEL).
    modelo_padrao = None
    if not tem_modelo:
        from django.conf import settings as _settings

        modelo_padrao = {
            "provider": getattr(_settings, "HARNESS_DEFAULT_PROVIDER", "openai"),
            "model_name": getattr(_settings, "HARNESS_DEFAULT_MODEL", "gpt-4o-mini"),
            "is_default": True,
        }

    # Extrai fontes RAG do live_status (steps do tipo "rag" com fontes).
    fontes_rag = []
    if active:
        live_status = (active.state_data or {}).get("live_status", {})
        for step in live_status.get("steps", []):
            if step.get("type") == "rag" and step.get("fontes"):
                fontes_rag.extend(step["fontes"])

    historico = []
    if active:
        from agente_runtime.grafo.react_loop_helpers import _texto_conteudo

        for m in (active.state_data or {}).get("messages", []):
            if m.get("role") not in ("user", "assistant"):
                continue
            item = dict(m)
            content = item.get("content", "")
            if not isinstance(content, str):
                item["content"] = _texto_conteudo(content)
            historico.append(item)

    return render(
        request,
        "interface_no_code/chat_agente.html",
        {
            "sessions": sessions,
            "active_session": active,
            "agentes": agentes,
            "historico": historico,
            # T164: causa real do FAILED (terminal_motivo) e erro de aprovação
            # só aparecem se o state_data chegar ao template. O trace por
            # mensagem (T165) vem embutido em cada item de historico.
            "state_data": (active.state_data or {}) if active else {},
            "ia_nao_conectada": not tem_modelo
            and (
                config is None
                or not (
                    config.byok_api_key_vault_ref
                    or config.byok_api_key_cifrada
                    or config.platform_api_key_vault_ref
                    or config.platform_api_key_cifrada
                )
            ),
            "modelo_padrao": modelo_padrao,
            "modelos_completos": modelos_completos,
            "fontes_rag": fontes_rag,
            "artifacts": list(active.artifacts.all()) if active else [],
        },
    )


@login_required
@require_http_methods(["POST"])
def nova_sessao(request):
    """Inicia uma sessão com um agente e a primeira mensagem do usuário."""
    from agente_runtime.models import AgentSession
    from interface_no_code.permissoes_ui import scoped_templates

    template_id = request.POST.get("agente_id")
    mensagem = request.POST.get("mensagem", "").strip()
    assunto = request.POST.get("assunto", "").strip()
    template = get_object_or_404(
        scoped_templates(request),
        pk=template_id,
    )

    # Guardrails de input: a primeira mensagem vale exatamente como as
    # demais (sem isso, o ataque de estreia pula o guardrail de injection).
    if mensagem:
        lista_anexos: list = []
        validacao = validar_input_completo(mensagem, lista_anexos)
        if not validacao.valido:
            from django.contrib import messages as dj_messages

            for motivo in validacao.motivos:
                dj_messages.error(request, motivo)
            return redirect("interface_no_code:chat_agente")
        mensagem = validacao.texto_limpo

    # max_turns e o teto absoluto de seguranca da sessao (default 600).
    # Nao eh mais o orçamento por input: esse controle virou o aviso
    # nao-bloqueante limite_aviso_turnos (configuravel pelo admin no template).
    limites_spec = (
        template.spec_json.get("limites", {}) if isinstance(template.spec_json, dict) else {}
    )
    sessao = AgentSession.objects.create(
        agent_template=template,
        employee=request.user.employee,
        subject=assunto,
        # max_turns mantem o default do modelo (teto absoluto alto);
        # nao mapeamos mais spec_json.limites.max_turns para ele.
        limite_aviso_turnos=limites_spec.get("limite_aviso_turnos")
        if isinstance(limites_spec.get("limite_aviso_turnos"), int)
        and limites_spec["limite_aviso_turnos"] >= 1
        else None,
        # T126: sem mensagem não há task — não nasça RUNNING presa
        status="COMPLETED" if not mensagem else "RUNNING",
        finished_at=None if mensagem else timezone.now(),
    )
    if mensagem:
        session_id = str(sessao.id)
        transaction.on_commit(lambda: executar_sessao.delay(session_id, mensagem))
    return redirect("interface_no_code:chat_agente_sessao", session_id=sessao.id)


@login_required
@require_http_methods(["POST"])
def retry_sessao(request, session_id):
    """Retenta a última mensagem de uma sessão que falhou."""
    from agente_runtime.services.estado_sessao import reabrir_para_retry

    tenant = getattr(request, "tenant", None)
    if tenant is None:
        return render(request, "interface_no_code/erro_tenant.html", status=403)

    sessao = _sessao_do_usuario(request, session_id, tenant)
    if sessao.status != "FAILED":
        return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)

    # Recuperar a última mensagem do usuário
    messages = (sessao.state_data or {}).get("messages", [])
    ultima_msg_usuario = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            ultima_msg_usuario = msg.get("content", "")
            break

    if not ultima_msg_usuario:
        return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)

    # Defesa em profundidade (issue #19): a mensagem armazenada já passou
    # pelo guardrail no ingresso, mas o retry é uma nova porta de execução —
    # revalida antes de disparar a task.
    revalidacao = validar_input_completo(ultima_msg_usuario, [])
    if not revalidacao.valido:
        from django.contrib import messages as dj_messages

        for motivo in revalidacao.motivos:
            dj_messages.error(request, motivo)
        return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)

    # T126: claim CAS FAILED -> RUNNING (double-click não dispara 2 tasks)
    if not reabrir_para_retry(sessao.id):
        return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)

    sid = str(sessao.id)
    transaction.on_commit(lambda: executar_sessao.delay(sid, revalidacao.texto_limpo))
    return redirect("interface_no_code:chat_agente_sessao", session_id=session_id)


@login_required
@require_http_methods(["POST"])
def encerrar_sessao(request, session_id):
    """Encerra manualmente uma sessão de chat (claim CAS, T126)."""
    from agente_runtime.services.estado_sessao import finalizar_sessao

    tenant = getattr(request, "tenant", None)
    if tenant is None:
        return render(request, "interface_no_code/erro_tenant.html", status=403)

    sessao = _sessao_do_usuario(request, session_id, tenant)
    finalizar_sessao(sessao.id, "COMPLETED", "encerrada pelo usuário")
    return redirect("interface_no_code:chat_agente")


@login_required
@require_http_methods(["GET"])
def chat_status_ajax(request, session_id):
    """Endpoint AJAX que retorna live_status da sessão em JSON."""
    tenant = getattr(request, "tenant", None)
    if tenant is None:
        return render(request, "interface_no_code/erro_tenant.html", status=403)

    sessao = _sessao_do_usuario(request, session_id, tenant)
    state_data = sessao.state_data or {}
    return JsonResponse(
        {
            "status": sessao.status,
            "current_turn": sessao.current_turn,
            "live_status": state_data.get("live_status", {"phase": "idle", "steps": []}),
        }
    )
