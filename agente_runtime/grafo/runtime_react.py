# TRACE: 008-alta-coesao-baixo-acoplamento | RuntimeReact refatorado: cache + batch + nodes | sha256:faaf8b29
"""RuntimeReact refatorado: usa nodes class-based, GraphCache e BatchLiveStatus.

Mantém API pública idêntica para compatibilidade.
"""

from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Command

from agente_runtime.grafo.checkpointer import configuracao_thread
from agente_runtime.grafo.graph_cache import GraphCache
from agente_runtime.grafo.isolar_conteudo import delimitar_conteudo_nao_confiavel
from agente_runtime.grafo.live_status import BatchLiveStatus
from agente_runtime.grafo.modelo import construir_chat_model
from agente_runtime.grafo.politica_guardrails import carregar_politica_tenant
from agente_runtime.grafo.react_loop_helpers import (
    _adicionar_step,
    _debitar,
    _extrair_prompt,
    _extrair_raciocinio,
    _montar_system_message,
    _para_mensagem,
    _persistir,
    _recuperar_rag_se_aplicavel,
    _registrar_io,
    _requer_aprovacao,
    _salvar_live_status,
    _texto_conteudo,
    logar_io,
)
from agente_runtime.services.memoria_sessao import (
    compactar_contexto,
    estourou_limite_contexto,
)
from billing_byok.services.roteador import RoteadorLLM

logger = logging.getLogger(__name__)


def regras_configuradas(sessao) -> dict:
    """Regras do template transportadas no estado do grafo (T148).

    Lê a forma dict de ``gates_config`` (formato único: ``{"gates": [...]}``
    com chaves próprias como ``requirement``/``verificacao``/``max_turns``;
    a forma lista legada não tem regras declaradas) e devolve os
    limites/regras que o grafo real passa a aplicar: ``max_turns`` efetivo,
    orçamento da sessão, requirements e ``output_schema``.

    Args:
        sessao: ``AgentSession`` com ``agent_template`` carregado.

    Returns:
        Dict com ``max_turns``, ``budget_limit``, ``regras_requisitos``,
        ``acao_requisito`` e ``output_schema``.
    """
    from agente_runtime.requisitos import extrair_requisitos

    template = sessao.agent_template
    cfg = template.gates_config if isinstance(template.gates_config, dict) else {}

    # max_turns é agora o teto absoluto de segurança anti-runaway (não o
    # orçamento por input). O controle por input é o limite_aviso_turnos
    # (aviso não bloqueante), lido do campo da sessão ou do spec_json.
    max_turns = int(sessao.max_turns or 600)
    max_cfg = cfg.get("max_turns")
    if isinstance(max_cfg, (int, float)) and int(max_cfg) >= 1:
        max_turns = max(max_turns, int(max_cfg))

    limite_aviso_turnos = sessao.limite_aviso_turnos
    if limite_aviso_turnos is None:
        limites_spec = (
            (template.spec_json or {}).get("limites", {})
            if isinstance(template.spec_json, dict)
            else {}
        )
        candidato = limites_spec.get("limite_aviso_turnos")
        if isinstance(candidato, (int, float)) and int(candidato) >= 1:
            limite_aviso_turnos = int(candidato)

    requisito = cfg.get("requirement")
    acao = requisito.get("acao_se_violar", "avisar") if isinstance(requisito, dict) else "avisar"

    # Limite de contexto para compactação automática (memória de curto prazo).
    limite_contexto = cfg.get("limite_contexto_tokens")
    if isinstance(limite_contexto, (int, float)) and int(limite_contexto) >= 1:
        limite_contexto = int(limite_contexto)
    else:
        limite_contexto = 8000

    # Falhas consecutivas da mesma ferramenta antes do encerramento gracioso.
    max_falhas = cfg.get("max_falhas_tool")
    if isinstance(max_falhas, (int, float)) and int(max_falhas) >= 1:
        max_falhas_tool = int(max_falhas)
    else:
        max_falhas_tool = 3

    return {
        "max_turns": max_turns,
        "max_falhas_tool": max_falhas_tool,
        "budget_limit": float(sessao.budget_limit),
        "regras_requisitos": extrair_requisitos(cfg),
        "acao_requisito": str(acao),
        "output_schema": template.output_schema
        if isinstance(template.output_schema, dict)
        else None,
        "limite_contexto_tokens": limite_contexto,
        "budget_por_input": int(sessao.max_turns or 15),
        "max_turns_total": max_turns,
        "limite_aviso_turnos": int(limite_aviso_turnos)
        if limite_aviso_turnos is not None
        else None,
    }


class RuntimeReact:
    """Executa sessões com o react_loop real (LLM + ToolNode + gates).

    Otimizações:
    - GraphCache: compila grafo 1x por fingerprint de tools
    - BatchLiveStatus: 1 DB write/turno (antes 12)
    - Class-based nodes: sem closures, testáveis isoladamente
    """

    def __init__(self, roteador=None, model_builder=None):
        self.roteador = roteador or RoteadorLLM()
        self.model_builder = model_builder or construir_chat_model

    @staticmethod
    def _custo(resposta, provider: str = "unknown", model_name: str = "unknown"):
        from billing_byok.services.pricing import calcular_custo_llm

        tokens = getattr(resposta, "usage_metadata", None) or {}
        usage = {
            "prompt_tokens": tokens.get("input_tokens", 0),
            "completion_tokens": tokens.get("output_tokens", 0),
            "cached_tokens": tokens.get("cached_tokens", 0),
        }
        return calcular_custo_llm(provider, model_name, usage)

    def _contexto(self, sessao):
        departamento = (
            sessao.employee.department if sessao.employee else sessao.agent_template.department
        )
        return {
            "session": sessao,
            "session_id": str(sessao.id),
            "turn": sessao.current_turn,
            "tenant_id": str(departamento.tenant_id),
            "department_id": str(departamento.id),
            "employee_id": str(sessao.employee_id) if sessao.employee_id else "",
            # A política é o mapa de autorização também na montagem das tools:
            # sem ela aqui, o bridge MCP recarregaria (e o guardrail de MCP
            # ficaria sem a autorização da sessão).
            "politica_ia": carregar_politica_tenant(str(departamento.tenant_id)),
        }

    def _estado_inicial(self, sessao, mensagem_inicial, live_status=None):
        estado = dict(sessao.state_data or {})
        mensagens = (
            list(estado.pop("messages", [])) if isinstance(estado.get("messages"), list) else []
        )

        # ── Compactação de contexto (memória de curto prazo) ──────────────
        # Quando o contexto acumulado excede o limite de tokens, as mensagens
        # antigas são resumidas e as últimas N são mantidas intactas. Isso
        # permite tarefas longas sem esgotar a janela de contexto do LLM.
        limite_tokens = int(regras_configuradas(sessao).get("limite_contexto_tokens", 8000))
        if estourou_limite_contexto(mensagens, limite_tokens):
            mensagens = compactar_contexto(mensagens, manter_ultimas=5, limite_tokens=limite_tokens)
            # Persiste o resumo para reuso em turnos subsequentes.
            from agente_runtime.services.memoria_sessao import MemoriaSessao

            memoria = MemoriaSessao(str(sessao.id))
            memoria.adicionar_resumo(
                "Contexto compactado automaticamente devido a limite de tokens."
            )

        objetos = [_para_mensagem(m) for m in mensagens if isinstance(m, dict)]

        live = live_status if live_status is not None else {"phase": "idle", "steps": []}

        # Item 13: persona e RAG em TODO turno (antes só no turno 0 — a partir
        # da 2ª mensagem o agente perdia persona e documentos). O id fixo faz o
        # reducer add_messages substituir o system prompt anterior (item 12).
        system_msg = self._montar_system_message(sessao, mensagem_inicial, live=live)
        rag_ctx, rag_info = self._recuperar_rag_se_aplicavel(sessao, mensagem_inicial)

        if rag_info:
            estado_rag = rag_info.get("estado", "ok")
            if estado_rag == "desligado":
                mensagem_rag = "RAG desligado (habilitar com RAG_HABILITADO=True)"
            elif estado_rag == "indisponivel":
                mensagem_rag = "RAG indisponivel: " + rag_info.get("erro", "erro desconhecido")
            elif rag_info["chars"] > 0:
                mensagem_rag = f"Recuperou contexto RAG ({rag_info['chars']} chars)"
            else:
                mensagem_rag = "RAG sem contexto relevante"
            if estado_rag in ("desligado", "indisponivel"):
                resultado_rag = estado_rag
            else:
                resultado_rag = "ok" if rag_info["chars"] > 0 else "vazio"
            _adicionar_step(
                live,
                "rag",
                mensagem_rag,
                phase="rag",
                duration_ms=rag_info["duration_ms"],
                chars=rag_info["chars"],
                result=resultado_rag,
            )
            _salvar_live_status(str(sessao.id), live)

        if rag_ctx:
            system_msg = (
                (system_msg or "")
                + "\n\n"
                + delimitar_conteudo_nao_confiavel(rag_ctx, origem="RAG", limite=4000)
            )
        if system_msg:
            objetos.insert(0, SystemMessage(id="system-prompt", content=system_msg))

        _adicionar_step(
            live,
            "prompt_assembly",
            "System prompt montado",
            phase="prompt_assembly",
            total_chars=len(system_msg) if system_msg else 0,
            has_rag=bool(rag_ctx),
        )
        _salvar_live_status(str(sessao.id), live)

        estado["live_status"] = live

        objetos.append(HumanMessage(content=mensagem_inicial))
        departamento = (
            sessao.employee.department if sessao.employee else sessao.agent_template.department
        )
        # T148: limites e regras do template aplicados no grafo real
        regras = regras_configuradas(sessao)

        # ── ReAct + Reflexão: configuração de auto-avaliação ──────────
        spec_json = sessao.agent_template.spec_json or {}
        if isinstance(spec_json, dict):
            limites_spec = spec_json.get("limites", {})
            if isinstance(limites_spec, dict):
                modo_reflexivo = bool(limites_spec.get("modo_reflexivo", False))
                max_ciclos_reflexao = int(limites_spec.get("max_ciclos_reflexao", 2))
            else:
                modo_reflexivo = False
                max_ciclos_reflexao = 2
        else:
            modo_reflexivo = False
            max_ciclos_reflexao = 2

        # ── Política de IA: injetada no state_data para guardrails em tempo real ──
        politica_ia = carregar_politica_tenant(str(departamento.tenant_id))
        estado["politica_ia"] = politica_ia

        estado.update(
            {
                "session_id": str(sessao.id),
                "tenant_id": str(departamento.tenant_id),
                "department_id": str(departamento.id),
                "employee_id": str(sessao.employee_id) if sessao.employee_id else "",
                "agent_template_id": (
                    str(sessao.agent_template_id) if sessao.agent_template_id else None
                ),
                "messages": objetos,
                "current_turn": sessao.current_turn,
                "max_turns": regras["max_turns"],
                "budget_por_input": regras.get("budget_por_input", 15),
                "max_turns_total": regras.get("max_turns_total", regras["max_turns"]),
                "budget_limit": regras["budget_limit"],
                "accumulated_cost": float(sessao.accumulated_cost),
                "status": "RUNNING",
                "pending_approval": False,
                "aprovacao": None,
                "terminal_motivo": None,
                "regras_requisitos": regras["regras_requisitos"],
                "acao_requisito": regras["acao_requisito"],
                "output_schema": regras["output_schema"],
                "live_status": estado.get("live_status", {"phase": "idle", "steps": []}),
                # Reflexão
                "modo_reflexivo": modo_reflexivo,
                "max_ciclos_reflexao": max_ciclos_reflexao,
                "ciclo_reflexao_atual": 0,
                # Aprovação automática: preserva do state_data (sessão de sistema) ou False.
                "aprovacao_automatica": bool(estado.get("aprovacao_automatica", False)),
                # Mapa de anonimização PII: inicia vazio.
                "mapa_anonimizacao": estado.get("mapa_anonimizacao", {}),
                # ── Turnos por input (contagem do input atual, reiniciada a cada mensagem) ──
                "turno_inicio_input": sessao.current_turn,
                "aviso_turnos_input_enviado": False,
                "limite_aviso_turnos": regras.get("limite_aviso_turnos"),
                # ── Falhas de ferramenta: contador reiniciado por input ──
                "falhas_tool": {},
                "max_falhas_tool": regras.get("max_falhas_tool", 3),
                # ── Guardrails de saída: estado transitório por input ──
                # Sem o reset, uma quarentena do input anterior deixaria o
                # contador em 1 e a próxima resposta legítima seria recusada
                # (issue #24).
                "verificacao_proativa_falhas": 0,
                "output_filter_bloqueado": False,
                "output_filter_motivos": [],
                "output_filter_tentativas": 0,
            }
        )
        return estado

    def _montar_system_message(self, sessao, consulta: str = "", live: dict | None = None):
        return _montar_system_message(sessao, consulta=consulta, live=live)

    def _recuperar_rag_se_aplicavel(self, sessao, consulta: str):
        return _recuperar_rag_se_aplicavel(sessao, consulta)

    def rodar(self, sessao, mensagem_inicial: str):
        """Inicia (ou continua) uma sessão react com uma mensagem do usuário."""
        from agente_runtime.ferramentas import montar_tools

        contexto = self._contexto(sessao)
        tools = montar_tools(sessao.agent_template, contexto)

        # Live status limpo para nova mensagem
        live_status_fresh = BatchLiveStatus(str(sessao.id))

        # Carrega estado anterior mas com live_status limpo
        estado = self._estado_inicial(
            sessao, mensagem_inicial, live_status=live_status_fresh.get_live_status()
        )

        _registrar_io(sessao, estado["current_turn"], "input", mensagem_inicial)

        logar_io(logger, sessao, "input", mensagem_inicial)

        # Live status: input step
        live_status_fresh.add_step("input", mensagem_inicial[:200], phase="input")

        # Guardrail pre (verificado no task antes de chamar rodar)
        live_status_fresh.add_step(
            "guardrail_pre",
            "Guardrails aprovados (Gatekeeper + ObservadorCusto)",
            phase="guardrail_pre",
            result="aprovado",
        )

        # Obtém grafo do cache (compila 1x por fingerprint de tools + model_builder + blueprint)
        blueprint = sessao.agent_template.blueprint or "react_loop"
        grafo = GraphCache.get_or_build(tools, self, self.model_builder, blueprint=blueprint)
        config = configuracao_thread(str(sessao.id))
        resultado = grafo.invoke(estado, config=config)

        # Guardrail post
        status_resultado = resultado.get("status", "UNKNOWN")
        live_status_fresh.add_step(
            "guardrail_post",
            f"Pos-processamento: status={status_resultado}",
            phase="guardrail_post",
            result=status_resultado,
        )

        # Output step
        live_status_fresh.add_step("output", "Sessao finalizada", phase="done")

        # Flush live_status (1 DB write)
        live_status_fresh.flush()

        # Atualiza resultado com live_status final
        resultado["live_status"] = live_status_fresh.get_live_status()

        return _persistir(self, sessao, resultado)

    def retomar(self, sessao, decisao: dict):
        """Retoma uma sessão congelada em aprovação com a decisão humana."""
        from agente_runtime.ferramentas import montar_tools

        # T121: se o pedido já foi decidido no Inbox, não re-aprova (só resume).
        # execution_request_id só é reprocessado quando ainda pendente (fluxo gate).
        er_id = decisao.get("execution_request_id")
        if er_id:
            from multi_tenant.models import ExecutionRequest

            pedido = ExecutionRequest.objects.filter(pk=er_id).first()
            ja_decidido = pedido is not None and pedido.status in {
                "approved",
                "denied",
                "completed",
                "failed",
            }
            if not ja_decidido:
                from multi_tenant.services import ExecutionBroker

                request = ExecutionBroker().approve_request(
                    execution_request_id=str(er_id),
                    approver=sessao.employee.user
                    if sessao.employee
                    else sessao.agent_template.employee.user
                    if sessao.agent_template.employee
                    else None,
                    approved=bool(decisao.get("aprovado")),
                    reason=str(decisao.get("motivo") or "Aprovação humana registrada."),
                )
                # T122: broker forbidden/denied vence o clique humano
                status_broker = str(request.get("status") or "").lower()
                if status_broker in {"denied", "forbidden", "not_found"}:
                    decisao = {
                        **decisao,
                        "aprovado": False,
                        "executar": False,
                        "status": request.get("status"),
                        "reason": request.get("reason"),
                    }
                else:
                    decisao = {
                        **decisao,
                        "status": request.get("status"),
                        "reason": request.get("reason"),
                        "executar": bool(decisao.get("aprovado")),
                    }
            else:
                # Pedido já decidido no Inbox: status do banco prevalece
                assert pedido is not None
                if pedido.status in {"denied"}:
                    decisao = {
                        **decisao,
                        "aprovado": False,
                        "executar": False,
                        "status": "denied",
                        "reason": str(decisao.get("motivo") or "Pedido negado."),
                    }
                elif pedido.status == "approved":
                    decisao = {
                        **decisao,
                        "status": "approved",
                        "executar": bool(decisao.get("aprovado", True)),
                    }

        # T124: payload editado no Inbox substitui o proposto original
        if decisao.get("edited_payload") and isinstance(decisao.get("edited_payload"), dict):
            decisao = {
                **decisao,
                "payload": decisao["edited_payload"],
                "args": decisao["edited_payload"].get("args", decisao["edited_payload"]),
            }

        contexto = self._contexto(sessao)
        tools = montar_tools(sessao.agent_template, contexto)
        blueprint = sessao.agent_template.blueprint or "react_loop"
        grafo = GraphCache.get_or_build(tools, self, self.model_builder, blueprint=blueprint)
        config = configuracao_thread(str(sessao.id))

        # Live status para retomada
        live_status_fresh = BatchLiveStatus(str(sessao.id))
        live_status_fresh.add_step("resume", "Retomada após aprovação humana", phase="resume")

        resultado = grafo.invoke(Command(resume=decisao), config=config)

        # Output step
        live_status_fresh.add_step("output", "Sessao finalizada", phase="done")
        live_status_fresh.flush()

        resultado["live_status"] = live_status_fresh.get_live_status()
        return _persistir(self, sessao, resultado)

    # --- auditoria ---

    def registrar_chamada_llm(
        self,
        *,
        estado,
        resposta,
        duracao_ms,
        provider,
        modelo,
        custo,
        usage,
    ):
        """Persiste traço, IO e custo da chamada LLM real (T146).

        Fonte da verdade: ``provider``/``modelo`` vêm do próprio nó com o
        ``response_metadata`` da resposta (cobre o modelo do agente — T145)
        em vez da resolução de tenant. Alimenta ``CustoRecurso`` e
        ``AgentTraceEvent`` (fontes do dashboard) e debita o custo na
        sessão. Best-effort: falha de auditoria nunca derruba a sessão
        (padrão T133).

        Args:
            estado: estado do grafo (session_id, tenant_id, current_turn...).
            resposta: ``AIMessage`` retornada pelo modelo.
            duracao_ms: duração da chamada em milissegundos.
            provider: provedor real da chamada.
            modelo: nome real do modelo da chamada.
            custo: custo em dólares calculado pelo pricing.
            usage: contadores ``prompt_tokens``/``completion_tokens``.
        """
        from agente_runtime.auditoria.registro import registrar_uso_llm
        from agente_runtime.models import AgentSession

        try:
            sessao = AgentSession.objects.get(pk=estado["session_id"])
        except AgentSession.DoesNotExist:
            return

        prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
        completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        raciocinio = None
        prompt_texto = ""
        resposta_texto = ""

        try:
            # Dinheiro primeiro: débito sobrevive a falha de traço.
            _debitar(sessao, custo)

            raciocinio = _extrair_raciocinio(resposta)
            prompt_texto = _extrair_prompt(estado)
            resposta_texto = _texto_conteudo(getattr(resposta, "content", ""))

            texto_intermediario = raciocinio or (
                f"Modelo {modelo} respondeu no turno {estado['current_turn']}: "
                f"{str(resposta_texto)[:200]}"
            )
            _registrar_io(
                sessao,
                estado["current_turn"],
                "intermediate",
                texto_intermediario,
                metadata={
                    "modelo": modelo,
                    "provedor": provider,
                    "tokens_input": prompt_tokens,
                    "tokens_output": completion_tokens,
                    "duracao_ms": duracao_ms,
                    "tem_raciocinio": bool(raciocinio),
                },
            )

            registrar_uso_llm(
                session=sessao,
                turn=estado["current_turn"],
                no="agente",
                tenant_id=estado["tenant_id"],
                department_id=estado.get("department_id"),
                provider=provider,
                modelo=modelo,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                custo=custo,
                detalhe={
                    "duracao_ms": duracao_ms,
                    "prompt": prompt_texto,
                    "resposta": resposta_texto,
                    "raciocinio": raciocinio,
                },
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "[S:%s] Falha ao persistir chamada LLM (auditoria best-effort)",
                str(estado.get("session_id", ""))[:8],
            )

    def _registrar_execucao_aprovacao(self, estado, exigidas):
        from agente_runtime.models import AgentSession
        from auditoria.services.financeiro import (
            detectar_operacao_financeira,
            marcar_rejeitada_por_bloqueio,
            registrar_proposta,
            resolver_connector,
        )
        from multi_tenant.models import ExecutionRequest, MachineInstance, PolicyRule, ResourceScope
        from multi_tenant.services import ExecutionBroker

        departamento = None
        tenant = None
        user = None
        if estado.get("department_id"):
            from multi_tenant.models import Department

            try:
                departamento = Department.objects.get(pk=estado["department_id"])
            except Department.DoesNotExist:
                departamento = None
        if estado.get("tenant_id"):
            from multi_tenant.models import Tenant

            try:
                tenant = Tenant.objects.get(pk=estado["tenant_id"])
            except Tenant.DoesNotExist:
                tenant = None
        if estado.get("employee_id"):
            from multi_tenant.models import Employee

            try:
                employee = Employee.objects.get(pk=estado["employee_id"])
                user = employee.user
            except Employee.DoesNotExist:
                user = None

        if not tenant or not departamento or not user:
            return []

        sessao = (
            AgentSession.objects.select_related(
                "agent_template__department", "employee__department"
            )
            .filter(pk=estado.get("session_id"))
            .first()
            if estado.get("session_id")
            else None
        )

        machine, _ = MachineInstance.objects.get_or_create(
            tenant=tenant,
            user=user,
            instance_key=f"runtime-{tenant.id}-{user.id}",
            defaults={"name": f"Runtime {user.username}"},
        )

        registros = []
        for chamada in exigidas:
            nome = chamada.get("name", "")
            args = chamada.get("args", {}) or {}
            connector = resolver_connector(sessao, nome) if sessao is not None else None
            resumo_financeiro = detectar_operacao_financeira(nome, args, connector)
            requer_financeiro = resumo_financeiro is not None

            # T132 no resume: o gate é re-executado com a decisão humana, mas o
            # pedido do ciclo interrompido NÃO pode ser duplicado — um pedido
            # novo ficaria `pending_policy` e o gate bloquearia a execução que o
            # humano acabou de aprovar. Reaproveita o pedido pendente da sessão.
            pendente = None
            if estado.get("session_id"):
                pendente = (
                    ExecutionRequest.objects.filter(
                        session_id=estado["session_id"],
                        action=nome,
                        # `approved`/`denied` entram porque o `retomar` registra
                        # a decisão no broker ANTES de re-invocar o grafo: o
                        # pedido do ciclo já está decidido e deve ser
                        # reaproveitado, nunca duplicado (nem nova transação).
                        status__in=["pending_policy", "pending_human", "approved", "denied"],
                    )
                    .order_by("-created_at")
                    .first()
                )
            if pendente is not None:
                motivo_pendente = ""
                if pendente.status == "denied":
                    from multi_tenant.models import ApprovalRecord

                    ultima_negacao = (
                        ApprovalRecord.objects.filter(execution_request=pendente, approved=False)
                        .order_by("-created_at")
                        .first()
                    )
                    motivo_pendente = str(getattr(ultima_negacao, "reason", "") or "Pedido negado.")
                elif requer_financeiro and isinstance(pendente.payload, dict):
                    if "financeiro" not in pendente.payload:
                        pendente.payload = {
                            **pendente.payload,
                            "financeiro": resumo_financeiro.para_dict(),
                        }
                        pendente.save(update_fields=["payload"])
                    if sessao is not None:
                        registrar_proposta(
                            session=sessao,
                            execution_request_id=str(pendente.id),
                            nome_tool=nome,
                            args=args,
                            connector=connector,
                            resumo=resumo_financeiro,
                        )
                registros.append(
                    {
                        "tool": nome,
                        "status": pendente.status,
                        "request_id": str(pendente.id),
                        "reason": motivo_pendente
                        or str(getattr(pendente, "decision_reason", "") or ""),
                        "reaproveitado": True,
                    }
                )
                continue

            # T131: gate unico (registry + REST/plugins); obter_ferramenta()
            # quebraria com FerramentaNaoEncontrada para fontes dinâmicas.
            requer = _requer_aprovacao(nome, estado) or requer_financeiro
            scope, _ = ResourceScope.objects.get_or_create(
                tenant=tenant,
                resource_id=f"tool:{nome}:{tenant.id}",
                defaults={
                    "name": f"Execução do tool {nome}",
                    "scope_type": "local",
                    "path": f"/srv/{tenant.name.lower()}/tools/{nome}",
                    "allowed_departments": [departamento.name],
                    "allowed_actions": [nome, "write", "read"],
                    "allow_read": True,
                    "allow_write": True,
                },
            )
            regra, _criada = PolicyRule.objects.get_or_create(
                tenant=tenant,
                resource_scope=scope,
                department=departamento,
                machine=machine,
                action=nome,
                defaults={
                    "decision": "require_approval" if requer else "allow",
                    "risk_level": "high" if requer else "low",
                    "reason": (
                        "Movimentação de dinheiro exige aprovação humana validando "
                        "destinatário e valor."
                        if requer_financeiro
                        else "Ação mutável que exige aprovação humana."
                        if requer
                        else "Ação permitida dentro do escopo local do departamento."
                    ),
                },
            )
            # Regra permissiva pré-existente não pode tirar a exigência
            # financeira; regra de negação explícita é preservada.
            if not _criada and requer_financeiro and regra.decision == "allow":
                regra.decision = "require_approval"
                regra.risk_level = "high"
                regra.reason = (
                    "Movimentação de dinheiro exige aprovação humana validando "
                    "destinatário e valor."
                )
                regra.save(update_fields=["decision", "risk_level", "reason"])
            payload = {"tool": nome, "args": args, "session_id": estado.get("session_id")}
            if requer_financeiro:
                payload["financeiro"] = resumo_financeiro.para_dict()
                payload["requer_aprovacao_humana"] = True
            resposta = ExecutionBroker().dispatch(
                tenant=tenant,
                user=user,
                department=departamento,
                machine=machine,
                action=nome,
                resource_scope=scope,
                payload=payload,
                session=estado.get("session_id"),
            )
            request_id = resposta.get("request_id")
            if requer_financeiro and request_id and sessao is not None:
                registrar_proposta(
                    session=sessao,
                    execution_request_id=str(request_id),
                    nome_tool=nome,
                    args=args,
                    connector=connector,
                    resumo=resumo_financeiro,
                )
                if str(resposta.get("status") or "") in {"denied", "forbidden"}:
                    marcar_rejeitada_por_bloqueio(
                        execution_request_id=str(request_id),
                        motivo=str(resposta.get("reason") or "Bloqueada pela política."),
                    )
            registros.append(
                {
                    "tool": nome,
                    "status": resposta.get("status"),
                    "request_id": request_id,
                    "reason": resposta.get("reason"),
                }
            )
        return registros
