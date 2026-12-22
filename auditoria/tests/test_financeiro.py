# TRACE: 008-alta-coesao-baixo-acoplamento | Testes da trilha financeira auditavel e da aprovacao humana obrigatoria. | sha256:03dd1c28
"""Testes da trilha financeira auditavel e da aprovacao humana obrigatoria.

Cobre: deteccao de movimentacao de dinheiro (inclusive MCP Nubank),
validacao de destinatario/valor no servidor, bloqueio de bypass por
aprovacao automatica, registro em TransacaoFinanceira e AgentTraceEvent,
fluxo completo do grafo (proposta -> aprovacao -> execucao), Inbox,
dashboards de auditoria/observabilidade e retencao/exportacao LGPD.
"""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

from agente_runtime.grafo.nodes.gate_node import GateNode
from agente_runtime.grafo.react_loop import RuntimeReact
from agente_runtime.grafo.react_loop_helpers import (
    _autorizada_por_broker,
    _eh_operacao_financeira,
    _requer_aprovacao,
)
from agente_runtime.models import AgentSession, AgentTemplate, AgentTraceEvent
from auditoria.models import TransacaoFinanceira
from auditoria.services.financeiro import (
    detectar_operacao_financeira,
    validar_payload_financeiro,
)
from ferramentas.models import ToolCallLog
from interface_no_code.models import PoliticaIA
from mcp_hub.models import McpPreset, McpServerConnector
from multi_tenant.models import (
    Department,
    Employee,
    ExecutionRequest,
    GovernanceLevel,
    MachineInstance,
    ResourceScope,
    Tenant,
)
from multi_tenant.services import ExecutionBroker
from observabilidade.compliance import exportar_dados, limpar_retidos

PAYLOAD_FINANCEIRO = {
    "financeiro": {
        "operacao": "pix",
        "valor": "150.00",
        "moeda": "BRL",
        "destinatario_nome": "Maria Silva",
        "destinatario_documento": "",
        "destinatario_chave": "maria@example.com",
        "descricao": "projeto x",
        "campos_ausentes": [],
    }
}
ARGS_PIX = {
    "valor": "150,00",
    "destinatario": "Maria Silva",
    "chave_pix": "maria@example.com",
    "descricao": "projeto x",
}


class ModeloPixFake(BaseChatModel):
    """Modelo fake que sempre pede um PIX e conclui depois do ToolMessage."""

    model_config = {"extra": "allow"}

    @property
    def _llm_type(self):
        return "fake-pix"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        ultima = messages[-1] if messages else None
        if ultima is not None and getattr(ultima, "type", "") == "tool":
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="PIX concluído."))]
            )
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "mcp_nubank__pix_create",
                                "args": dict(ARGS_PIX),
                                "id": "call_pix_1",
                                "type": "tool_call",
                            }
                        ],
                    )
                )
            ]
        )


@pytest.fixture
def ambiente_financeiro(db, politica_liberada):
    tenant = Tenant.objects.create(name="Empresa Financeira", active_plan_status="ACTIVE")
    politica_liberada(
        tenant,
        mcp_habilitado=True,
        mcp_conectores_customizados_permitidos=False,
        mcp_categorias_permitidas="financeiro",
        mcp_presets_permitidos="",
        mcp_presets_proibidos="",
    )
    dept = Department.objects.create(tenant=tenant, name="Financeiro")
    gov = GovernanceLevel.objects.create(
        tenant=tenant, name="Gerente Financeiro", pode_executar_rotinas=True
    )
    user = User.objects.create_user(username="fin_gestor", password="senha-forte-123")
    emp = Employee.objects.create(
        user=user,
        department=dept,
        governance_level=gov,
        is_department_admin=True,
    )
    preset, _ = McpPreset.objects.get_or_create(
        nome="Nubank (Oficial)",
        defaults={
            "descricao": "Conector oficial do Nubank via MCP.",
            "categoria": "financeiro",
            "icon": "💜",
            "transport_type": "STREAMABLE_HTTP",
            "endpoint_url": "https://mcp.nubank.com.br/mcp",
            "requires_api_key": False,
            "config_fields": [],
            "oauth_nativo": True,
            "is_active": True,
        },
    )
    politica = PoliticaIA.objects.get(tenant=tenant, ativo=True)
    politica.mcp_presets_permitidos = str(preset.id)
    politica.save(update_fields=["mcp_presets_permitidos"])
    connector = McpServerConnector.objects.create(
        tenant=tenant,
        department=dept,
        name="Nubank",
        transport_type="STREAMABLE_HTTP",
        endpoint_url="https://mcp.nubank.com.br/mcp",
        preset_origin=preset,
        is_active=True,
    )
    agente = AgentTemplate.objects.create(department=dept, name="Agente Nubank", tool_allowlist=[])
    agente.mcp_servers.add(connector)
    sessao = AgentSession.objects.create(agent_template=agente, employee=emp, status="RUNNING")
    return {
        "tenant": tenant,
        "dept": dept,
        "user": user,
        "emp": emp,
        "preset": preset,
        "connector": connector,
        "agente": agente,
        "sessao": sessao,
    }


def _tool_nubank(preset, execucoes=None):
    def executar(valor: str, destinatario: str, chave_pix: str = "", descricao: str = "") -> str:
        if execucoes is not None:
            execucoes.append({"valor": valor, "destinatario": destinatario})
        return "comprovante-pix-001"

    return StructuredTool.from_function(
        func=executar,
        name="mcp_nubank__pix_create",
        description="Cria um PIX no Nubank oficial",
        metadata={
            "tool_category": "mcp",
            "tool_origin": "mcp",
            "mcp_preset_id": str(preset.id),
            "mcp_categoria": "financeiro",
        },
    )


def _runtime_pix():
    return RuntimeReact(
        model_builder=lambda tenant, tools=None, agent_template_id=None: ModeloPixFake()
    )


def _texto_estado_para_gate(sessao, tool, args, **extra):
    connector = sessao.agent_template.mcp_servers.first()
    preset_id = str(connector.preset_origin_id) if connector and connector.preset_origin_id else ""
    return {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"name": tool, "args": args, "id": "c1", "type": "tool_call"}],
            )
        ],
        "session_id": str(sessao.id),
        "current_turn": 1,
        "politica_ia": {
            "provedores_permitidos": ["openai"],
            "categorias_tools_permitidas": ["leitura", "escrita"],
            "tools_proibidas": [],
            "mcp_habilitado": True,
            "mcp_presets_permitidos": [preset_id] if preset_id else [],
            "mcp_categorias_permitidas": ["financeiro"],
        },
        **extra,
    }


# -- Deteccao e validacao -----------------------------------------------------


class TestDeteccaoFinanceira:
    def test_pix_create_e_detectado_com_valor_e_destinatario(self):
        resumo = detectar_operacao_financeira("mcp_nubank__pix_create", ARGS_PIX)
        assert resumo is not None
        assert resumo.operacao == "pix"
        assert resumo.valor == Decimal("150.00")
        assert resumo.moeda == "BRL"
        assert resumo.destinatario_nome == "Maria Silva"
        assert resumo.destinatario_chave == "maria@example.com"
        assert resumo.campos_ausentes == ()

    def test_handoff_entre_agentes_nao_e_classificado_como_dinheiro(self):
        resumo = detectar_operacao_financeira(
            "transferencia",
            {"destino": "Agente Financeiro", "mensagem": "cuide desta tarefa"},
            None,
        )
        assert resumo is None

    def test_transferencia_com_valor_e_destinatario_aninhado_e_financeira(self):
        resumo = detectar_operacao_financeira(
            "transferir",
            {
                "valor": "1.234,56",
                "destinatario": {"nome": "Maria Silva", "chave": "maria@example.com"},
            },
            None,
        )
        assert resumo is not None
        assert resumo.operacao == "transferencia"
        assert str(resumo.valor) == "1234.56"
        assert resumo.destinatario_nome == "Maria Silva"
        assert resumo.destinatario_chave == "maria@example.com"

    def test_leitura_de_saldo_nao_exige_aprovacao_financeira(self):
        assert detectar_operacao_financeira("mcp_nubank__get_balance", {}) is None
        assert detectar_operacao_financeira("consultar_saldo", {}) is None
        assert detectar_operacao_financeira("mcp_nubank__list_transactions", {}) is None

    def test_tool_de_conector_financeiro_desconhecida_e_fail_closed(self):
        class PresetFake:
            categoria = "financeiro"

        class ConnectorFake:
            preset_origin = PresetFake()

        resumo = detectar_operacao_financeira("mcp_banco__transferir_agora", {}, ConnectorFake())
        assert resumo is not None
        assert resumo.operacao == "transferencia"
        assert "valor" in resumo.campos_ausentes
        assert "destinatario" in resumo.campos_ausentes

    def test_tool_desconhecida_em_conector_financeiro_exige_aprovacao(self):
        class PresetFake:
            categoria = "financeiro"

        class ConnectorFake:
            preset_origin = PresetFake()

        assert (
            detectar_operacao_financeira("mcp_banco__cancelar_cartao", {}, ConnectorFake())
            is not None
        )
        assert (
            detectar_operacao_financeira("mcp_banco__consultar_cartao", {}, ConnectorFake()) is None
        )

    def test_payload_sem_valor_ou_destinatario_e_rejeitado(self):
        ok, motivo = validar_payload_financeiro(
            {"financeiro": {"valor": "", "destinatario_nome": "Maria"}}
        )
        assert ok is False
        assert "Valor" in motivo

        ok, motivo = validar_payload_financeiro(
            {"financeiro": {"valor": "10.00", "destinatario_nome": ""}}
        )
        assert ok is False
        assert "Destinatario" in motivo

        ok, motivo = validar_payload_financeiro(
            {"financeiro": {"valor": "0", "destinatario_nome": "Maria"}}
        )
        assert ok is False
        assert "Valor" in motivo

        assert validar_payload_financeiro(PAYLOAD_FINANCEIRO) == (True, "")
        assert validar_payload_financeiro({"tool": "comm_skill"}) == (True, "")


# -- Gate e aprovacao automatica ----------------------------------------------


class TestGateFinanceiro:
    def test_requer_aprovacao_para_pix_mcp_mesmo_fora_do_catalogo(self, ambiente_financeiro):
        estado = {"session_id": str(ambiente_financeiro["sessao"].id)}
        assert _requer_aprovacao("mcp_nubank__pix_create", estado) is True
        assert _requer_aprovacao("mcp_nubank__consultar_saldo", estado) is False
        assert _eh_operacao_financeira("mcp_nubank__pix_create", estado, ARGS_PIX) is True

    def test_aprovacao_automatica_nao_libera_pagamento(self, ambiente_financeiro):
        estado = {
            "session_id": str(ambiente_financeiro["sessao"].id),
            "aprovacao_automatica": True,
            "aprovacao": {"aprovado": True, "executar": True},
        }
        ok, motivo = _autorizada_por_broker(estado, "mcp_nubank__pix_create")
        assert ok is False
        assert motivo

    def test_aprovacao_automatica_continua_valendo_para_acao_comum(self, ambiente_financeiro):
        estado = {
            "session_id": str(ambiente_financeiro["sessao"].id),
            "aprovacao_automatica": True,
            "aprovacao": {"aprovado": True, "executar": True},
        }
        ok, motivo = _autorizada_por_broker(estado, "comm_skill")
        assert ok is True
        assert motivo == ""

    def test_gate_node_nao_autoaprova_pagamento(self, ambiente_financeiro):
        node = GateNode([], None)
        estado = _texto_estado_para_gate(
            ambiente_financeiro["sessao"],
            "mcp_nubank__pix_create",
            dict(ARGS_PIX),
            aprovacao_automatica=True,
        )
        saida = node(estado)
        assert saida["aprovacao"]["aprovado"] is False
        assert saida["aprovacao"].get("automatico") is not True


# -- Fluxo completo no runtime ------------------------------------------------


class TestFluxoFinanceiroRuntime:
    def test_pix_sem_aprovacao_fica_aguardando_e_registra_trilha(self, ambiente_financeiro):
        execucoes = []
        sessao = ambiente_financeiro["sessao"]
        ferramenta = _tool_nubank(ambiente_financeiro["preset"], execucoes)

        with patch("agente_runtime.ferramentas.montar_tools", return_value=[ferramenta]):
            runtime = _runtime_pix()
            runtime.rodar(sessao, "pague 150 reais para Maria")

        sessao.refresh_from_db()
        assert sessao.status == "WAITING_FOR_APPROVAL"
        assert execucoes == []
        assert not ToolCallLog.objects.filter(session=sessao).exists()

        transacao = TransacaoFinanceira.objects.get(session=sessao)
        assert transacao.status == "aguardando_aprovacao"
        assert transacao.operacao == "pix"
        assert transacao.valor == Decimal("150.00")
        assert transacao.destinatario_nome == "Maria Silva"
        assert transacao.ferramenta == "mcp_nubank__pix_create"
        assert transacao.preset == ambiente_financeiro["preset"]
        assert transacao.connector == ambiente_financeiro["connector"]
        assert transacao.aprovador is None
        assert transacao.payload_proposto["chave_pix"] == "maria@example.com"

        pedido = ExecutionRequest.objects.get(session=sessao)
        assert pedido.status == "pending_policy"
        assert pedido.approval_required is True
        assert pedido.payload["financeiro"]["valor"] == "150.00"
        assert pedido.payload["financeiro"]["destinatario_nome"] == "Maria Silva"
        assert pedido.payload["requer_aprovacao_humana"] is True

        assert AgentTraceEvent.objects.filter(
            session=sessao, no="financeiro", detalhe__evento="transacao_proposta"
        ).exists()

    def test_pix_aprovado_executa_e_fecha_trilha(self, ambiente_financeiro):
        execucoes = []
        sessao = ambiente_financeiro["sessao"]
        ferramenta = _tool_nubank(ambiente_financeiro["preset"], execucoes)

        with patch("agente_runtime.ferramentas.montar_tools", return_value=[ferramenta]):
            runtime = _runtime_pix()
            runtime.rodar(sessao, "pague 150 reais para Maria")
            sessao.refresh_from_db()
            pedido = ExecutionRequest.objects.get(session=sessao)

            runtime.retomar(
                sessao,
                {
                    "aprovado": True,
                    "motivo": "Destinatário e valor conferidos",
                    "execution_request_id": str(pedido.id),
                },
            )

        sessao.refresh_from_db()
        assert sessao.status == "COMPLETED"
        assert execucoes == [{"valor": "150,00", "destinatario": "Maria Silva"}]

        transacao = TransacaoFinanceira.objects.get(session=sessao)
        assert transacao.status == "executada"
        assert transacao.aprovador == ambiente_financeiro["user"]
        assert transacao.aprovado_em is not None
        assert transacao.motivo_decisao == "Destinatário e valor conferidos"
        assert "comprovante-pix-001" in transacao.resultado_resumo
        assert TransacaoFinanceira.objects.filter(execution_request_id=str(pedido.id)).count() == 1

        assert AgentTraceEvent.objects.filter(
            session=sessao, no="financeiro", detalhe__evento="transacao_decidida"
        ).exists()
        assert AgentTraceEvent.objects.filter(
            session=sessao, no="financeiro", detalhe__evento="transacao_resultado"
        ).exists()

    def test_pix_rejeitado_nao_executa_e_marca_rejeitada(self, ambiente_financeiro):
        execucoes = []
        sessao = ambiente_financeiro["sessao"]
        ferramenta = _tool_nubank(ambiente_financeiro["preset"], execucoes)

        with patch("agente_runtime.ferramentas.montar_tools", return_value=[ferramenta]):
            runtime = _runtime_pix()
            runtime.rodar(sessao, "pague 150 reais para Maria")
            sessao.refresh_from_db()
            pedido = ExecutionRequest.objects.get(session=sessao)
            runtime.retomar(
                sessao,
                {
                    "aprovado": False,
                    "motivo": "Destinatário suspeito",
                    "execution_request_id": str(pedido.id),
                },
            )

        sessao.refresh_from_db()
        assert execucoes == []
        assert not ToolCallLog.objects.filter(session=sessao).exists()
        transacao = TransacaoFinanceira.objects.get(session=sessao)
        assert transacao.status == "rejeitada"
        assert transacao.aprovador == ambiente_financeiro["user"]
        assert transacao.motivo_decisao == "Destinatário suspeito"


# -- Broker e Inbox -----------------------------------------------------------


class TestAprovacaoNoServidor:
    def _pedido_financeiro(self, ambiente, payload=None):
        return ExecutionRequest.objects.create(
            tenant=ambiente["tenant"],
            user=ambiente["user"],
            department=ambiente["dept"],
            machine=MachineInstance.objects.create(
                tenant=ambiente["tenant"],
                user=ambiente["user"],
                instance_key="pc-fin",
                name="PC Fin",
            ),
            resource_scope=ResourceScope.objects.create(
                tenant=ambiente["tenant"],
                name="Escopo Fin",
                scope_type="local",
                resource_id="escopo-fin",
                path="/srv/fin",
                allowed_departments=[ambiente["dept"].name],
                allowed_actions=["mcp_nubank__pix_create"],
                allow_read=True,
                allow_write=True,
            ),
            session=ambiente["sessao"],
            action="mcp_nubank__pix_create",
            payload=payload if payload is not None else dict(PAYLOAD_FINANCEIRO),
            status="pending_policy",
            risk_level="high",
            approval_required=True,
        )

    def test_broker_recusa_aprovacao_sem_valor_ou_destinatario(self, ambiente_financeiro):
        pedido = self._pedido_financeiro(
            ambiente_financeiro,
            payload={"financeiro": {"valor": "", "destinatario_nome": ""}},
        )
        transacao = TransacaoFinanceira.objects.create(
            tenant=ambiente_financeiro["tenant"],
            department=ambiente_financeiro["dept"],
            session=ambiente_financeiro["sessao"],
            execution_request=pedido,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            status="aguardando_aprovacao",
        )
        resultado = ExecutionBroker().approve_request(
            execution_request_id=str(pedido.id),
            approver=ambiente_financeiro["user"],
            approved=True,
            reason="tentativa sem dados",
        )
        assert resultado["status"] == "forbidden"
        pedido.refresh_from_db()
        transacao.refresh_from_db()
        assert pedido.status == "pending_policy"
        assert transacao.status == "aguardando_aprovacao"

    def test_broker_valida_financeiro_mesmo_com_regra_permissiva(self, ambiente_financeiro):
        from multi_tenant.models import PolicyRule

        base = self._pedido_financeiro(ambiente_financeiro)
        # Regra pré-existente permissiva não pode liberar movimentação de dinheiro.
        PolicyRule.objects.create(
            tenant=ambiente_financeiro["tenant"],
            resource_scope=base.resource_scope,
            department=ambiente_financeiro["dept"],
            machine=base.machine,
            action="mcp_nubank__pix_create",
            decision="allow",
            risk_level="low",
            reason="liberado pela política local",
        )
        resultado = ExecutionBroker().dispatch(
            tenant=ambiente_financeiro["tenant"],
            user=ambiente_financeiro["user"],
            department=ambiente_financeiro["dept"],
            machine=base.machine,
            action="mcp_nubank__pix_create",
            resource_scope=base.resource_scope,
            payload={
                "tool": "mcp_nubank__pix_create",
                "args": dict(ARGS_PIX),
                "session_id": str(ambiente_financeiro["sessao"].id),
                **PAYLOAD_FINANCEIRO,
            },
            session=ambiente_financeiro["sessao"],
        )
        assert resultado["status"] == "pending_approval"
        assert resultado["approval_required"] is True
        pedido_novo = ExecutionRequest.objects.get(pk=resultado["request_id"])
        transacao = TransacaoFinanceira.objects.create(
            tenant=ambiente_financeiro["tenant"],
            department=ambiente_financeiro["dept"],
            session=ambiente_financeiro["sessao"],
            execution_request=pedido_novo,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("150.00"),
            destinatario_nome="Maria Silva",
            status="aguardando_aprovacao",
        )

        aprovado = ExecutionBroker().approve_request(
            execution_request_id=str(pedido_novo.id),
            approver=ambiente_financeiro["user"],
            approved=True,
            reason="ok",
        )
        assert aprovado["status"] == "approved"
        transacao.refresh_from_db()
        assert transacao.status == "aprovada"
        assert transacao.aprovador == ambiente_financeiro["user"]

    def test_inbox_exige_confirmacao_explicita_e_exibe_dados(self, ambiente_financeiro):
        pedido = self._pedido_financeiro(ambiente_financeiro)
        transacao = TransacaoFinanceira.objects.create(
            tenant=ambiente_financeiro["tenant"],
            department=ambiente_financeiro["dept"],
            session=ambiente_financeiro["sessao"],
            execution_request=pedido,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("150.00"),
            destinatario_nome="Maria Silva",
            destinatario_chave="maria@example.com",
            status="aguardando_aprovacao",
        )
        client = Client()
        client.force_login(ambiente_financeiro["user"])

        resp = client.get(reverse("interface_no_code:inbox_aprovacao"))
        assert resp.status_code == 200
        html = resp.content.decode()
        assert "Movimentação financeira" in html
        assert "Maria Silva" in html
        assert "150.00" in html
        assert 'name="confirmar_financeiro"' in html

        url = reverse("interface_no_code:decidir_aprovacao", args=[pedido.id, "aprovar"])
        resp_sem = client.post(url, {})
        assert resp_sem.status_code == 302
        pedido.refresh_from_db()
        transacao.refresh_from_db()
        assert pedido.status == "pending_policy"
        assert transacao.status == "aguardando_aprovacao"

        resp_com = client.post(url, {"confirmar_financeiro": "1", "feedback": "conferido"})
        assert resp_com.status_code == 302
        pedido.refresh_from_db()
        transacao.refresh_from_db()
        assert pedido.status == "approved"
        assert transacao.status == "aprovada"
        assert transacao.aprovador == ambiente_financeiro["user"]
        assert transacao.motivo_decisao == "conferido"

    def test_inbox_editar_valida_payload_novo_e_sincroniza_transacao(self, ambiente_financeiro):
        pedido = self._pedido_financeiro(ambiente_financeiro)
        transacao = TransacaoFinanceira.objects.create(
            tenant=ambiente_financeiro["tenant"],
            department=ambiente_financeiro["dept"],
            session=ambiente_financeiro["sessao"],
            execution_request=pedido,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("150.00"),
            destinatario_nome="Maria Silva",
            destinatario_chave="maria@example.com",
            status="aguardando_aprovacao",
        )
        client = Client()
        client.force_login(ambiente_financeiro["user"])
        url = reverse("interface_no_code:decidir_aprovacao", args=[pedido.id, "editar"])
        payload_novo = {
            "tool": "mcp_nubank__pix_create",
            "args": {
                "valor": "200,00",
                "destinatario": "Ana Souza",
                "chave_pix": "ana@example.com",
            },
            "financeiro": {
                "operacao": "pix",
                "valor": "200.00",
                "moeda": "BRL",
                "destinatario_nome": "Ana Souza",
                "destinatario_documento": "",
                "destinatario_chave": "ana@example.com",
                "descricao": "ajustado",
                "campos_ausentes": [],
            },
        }

        # Sem confirmação explícita não decide.
        resp = client.post(url, {"novo_payload": json.dumps(payload_novo)})
        assert resp.status_code == 302
        pedido.refresh_from_db()
        transacao.refresh_from_db()
        assert pedido.status == "pending_policy"
        assert pedido.payload["financeiro"]["valor"] == "150.00"
        assert transacao.status == "aguardando_aprovacao"

        # Payload financeiro inválido é recusado antes de qualquer decisão.
        invalido = {
            **payload_novo,
            "financeiro": {**payload_novo["financeiro"], "valor": "0"},
        }
        resp = client.post(
            url,
            {
                "novo_payload": json.dumps(invalido),
                "confirmar_financeiro": "1",
            },
        )
        assert resp.status_code == 302
        pedido.refresh_from_db()
        assert pedido.status == "pending_policy"
        assert pedido.payload["financeiro"]["valor"] == "150.00"

        resp = client.post(
            url,
            {
                "novo_payload": json.dumps(payload_novo),
                "confirmar_financeiro": "1",
                "feedback": "destinatário e valor revisados",
            },
        )
        assert resp.status_code == 302
        pedido.refresh_from_db()
        transacao.refresh_from_db()
        assert pedido.status == "approved"
        assert pedido.payload["financeiro"]["valor"] == "200.00"
        assert pedido.payload["financeiro"]["destinatario_nome"] == "Ana Souza"
        assert transacao.status == "aprovada"
        assert transacao.valor == Decimal("200.00")
        assert transacao.destinatario_nome == "Ana Souza"
        assert transacao.destinatario_chave == "ana@example.com"
        assert transacao.motivo_decisao == "destinatário e valor revisados"

        # Edição tardia de pedido já decidido é idempotente e não altera o
        # payload aprovado nem a trilha financeira.
        tardio = {
            **payload_novo,
            "financeiro": {**payload_novo["financeiro"], "valor": "999.00"},
        }
        client.post(
            url,
            {
                "novo_payload": json.dumps(tardio),
                "confirmar_financeiro": "1",
                "feedback": "tentativa tardia",
            },
        )
        pedido.refresh_from_db()
        transacao.refresh_from_db()
        assert pedido.payload["financeiro"]["valor"] == "200.00"
        assert transacao.valor == Decimal("200.00")


# -- Observabilidade, auditoria e LGPD ---------------------------------------


class TestDeteccaoNoBroker:
    _pedido_financeiro = TestAprovacaoNoServidor._pedido_financeiro

    def test_dispatch_detecta_financeiro_mesmo_sem_marcador_no_payload(self, ambiente_financeiro):
        from multi_tenant.models import PolicyRule

        base = self._pedido_financeiro(ambiente_financeiro)
        PolicyRule.objects.create(
            tenant=ambiente_financeiro["tenant"],
            resource_scope=base.resource_scope,
            department=ambiente_financeiro["dept"],
            machine=base.machine,
            action="mcp_nubank__pix_create",
            decision="allow",
            risk_level="low",
            reason="liberado pela política local",
        )
        resultado = ExecutionBroker().dispatch(
            tenant=ambiente_financeiro["tenant"],
            user=ambiente_financeiro["user"],
            department=ambiente_financeiro["dept"],
            machine=base.machine,
            action="mcp_nubank__pix_create",
            resource_scope=base.resource_scope,
            payload={
                "tool": "mcp_nubank__pix_create",
                "args": dict(ARGS_PIX),
                "session_id": str(ambiente_financeiro["sessao"].id),
            },
            session=ambiente_financeiro["sessao"],
        )
        assert resultado["status"] == "pending_approval"
        assert resultado["approval_required"] is True
        pedido = ExecutionRequest.objects.get(pk=resultado["request_id"])
        assert pedido.payload["financeiro"]["valor"] == "150.00"
        assert pedido.payload["financeiro"]["destinatario_nome"] == "Maria Silva"
        assert pedido.payload["requer_aprovacao_humana"] is True

        # A partir daqui a aprovação humana valida o payload detectado.
        aprovado = ExecutionBroker().approve_request(
            execution_request_id=str(pedido.id),
            approver=ambiente_financeiro["user"],
            approved=True,
            reason="destinatário e valor conferidos",
        )
        assert aprovado["status"] == "approved"


class TestVisibilidadeEAuditoriaFinanceira:
    @pytest.mark.django_db
    def test_auditoria_dashboard_lista_transacao_financeira(self):
        from interface_no_code.test_gestao import criar_empresa, criar_usuario

        tenant, dept = criar_empresa()
        criar_usuario("supervisor", dept, username="sup_fin")
        TransacaoFinanceira.objects.create(
            tenant=tenant,
            department=dept,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("150.00"),
            destinatario_nome="Maria Silva",
            status="executada",
        )
        client = Client()
        assert client.login(username="sup_fin", password="admin123")
        resp = client.get(reverse("auditoria:dashboard"))
        assert resp.status_code == 200
        html = resp.content.decode()
        assert "Transações financeiras" in html
        assert "Maria Silva" in html
        assert "150" in html

    def test_observabilidade_dashboard_mostra_transacoes_e_eventos(self, ambiente_financeiro):
        sessao = ambiente_financeiro["sessao"]
        TransacaoFinanceira.objects.create(
            tenant=ambiente_financeiro["tenant"],
            department=ambiente_financeiro["dept"],
            session=sessao,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("150.00"),
            destinatario_nome="Maria Silva",
            status="executada",
        )
        AgentTraceEvent.objects.create(
            session=sessao,
            turn=1,
            tipo="aprovacao",
            no="financeiro",
            detalhe={"evento": "transacao_proposta", "ferramenta": "mcp_nubank__pix_create"},
        )
        client = Client()
        client.force_login(ambiente_financeiro["user"])
        resp = client.get(reverse("observabilidade:dashboard"))
        assert resp.status_code == 200
        html = resp.content.decode()
        assert "Movimentações financeiras observadas" in html
        assert "Maria Silva" in html
        assert "transacao_proposta" in html

    @pytest.mark.django_db
    def test_retencao_por_tenant_e_exportacao_incluem_transacoes(self):
        from interface_no_code.test_gestao import criar_empresa

        tenant_a, dept_a = criar_empresa()
        tenant_b = Tenant.objects.create(name="Empresa B Fin")
        dept_b = Department.objects.create(tenant=tenant_b, name="Financeiro")
        transacao_a = TransacaoFinanceira.objects.create(
            tenant=tenant_a,
            department=dept_a,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("150.00"),
            destinatario_nome="Maria Silva",
            status="executada",
        )
        transacao_b = TransacaoFinanceira.objects.create(
            tenant=tenant_b,
            department=dept_b,
            ferramenta="mcp_nubank__pix_create",
            operacao="pix",
            valor=Decimal("90.00"),
            destinatario_nome="João Souza",
            status="executada",
        )
        antigo = timezone.now() - timedelta(days=60)
        TransacaoFinanceira.objects.filter(pk__in=[transacao_a.pk, transacao_b.pk]).update(
            created_at=antigo
        )

        exportado = exportar_dados(str(tenant_a.id))
        assert len(exportado["transacoes_financeiras"]) == 1
        assert exportado["transacoes_financeiras"][0]["destinatario_nome"] == "Maria Silva"

        removidos = limpar_retidos(str(tenant_a.id), dias=90, dias_auditoria=30)
        assert removidos.get("transacoes_financeiras", 0) >= 1
        assert not TransacaoFinanceira.objects.filter(pk=transacao_a.pk).exists()
        assert TransacaoFinanceira.objects.filter(pk=transacao_b.pk).exists()
