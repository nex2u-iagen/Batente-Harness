# TRACE: 008-alta-coesao-baixo-acoplamento | `GateNode` — aprovação humana via `interrupt()` | sha256:57ceabe6
"""GateNode: Interrompe para aprovação humana quando tool mutável é chamada."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage
from langgraph.types import interrupt

from agente_runtime.grafo.nodes.base import BaseNode
from agente_runtime.grafo.react_loop_helpers import (
    EstadoReact,
    _adicionar_step,
    _eh_operacao_financeira,
    _registrar_io_por_id,
    _requer_aprovacao,
    _salvar_live_status,
    _verificar_decisao_broker,
)

_STATUS_BLOQUEIO = frozenset({"denied", "forbidden", "not_found"})


def _status_bloqueia(decisao: dict | None) -> bool:
    """T122: broker denied/forbidden/not_found nunca libera execução."""
    if not decisao:
        return False
    status = str(decisao.get("status") or "").lower()
    if status in _STATUS_BLOQUEIO:
        return True
    return False


def _rejeitar_por_bloqueio(ultima, exigidas, decisao, estado) -> dict[str, Any]:
    """Monta AIMessage final sem tools e registra gate rejeitado (fail-closed)."""
    motivo = str(
        decisao.get("reason") or decisao.get("motivo") or "Decisão do broker bloqueou a execução."
    )
    revisada = AIMessage(content=f"Ação não autorizada: {motivo}", tool_calls=[], id=ultima.id)
    live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
    _adicionar_step(
        live,
        "gate",
        f"Gate bloqueado pelo broker: {motivo}",
        phase="gate",
        tools=[c["name"] for c in exigidas],
        result="denied",
    )
    _salvar_live_status(estado["session_id"], live)
    _registrar_io_por_id(
        estado,
        "gate_output",
        f"Broker bloqueou execução: {motivo}",
        metadata={"decisao": decisao},
    )
    return {
        "messages": [revisada],
        "aprovacao": {**(decisao or {}), "aprovado": False, "executar": False},
    }


class GateNode(BaseNode):
    """Node de gate para aprovação humana de tools mutáveis."""

    def __call__(self, estado: EstadoReact) -> dict[str, Any]:
        ultima = estado["messages"][-1]
        chamadas = list(getattr(ultima, "tool_calls", None) or [])
        exigidas = [c for c in chamadas if _requer_aprovacao(c.get("name", ""), estado)]

        # ── Aprovação automática (sessões autônomas / tarefas rotineiras) ──
        # Não congela em WAITING_FOR_APPROVAL: aprova diretamente e prossegue.
        # Movimentação de dinheiro NUNCA é aprovada automaticamente: exige
        # decisão humana explícita validando destinatário e valor.
        financeiras = [
            c
            for c in exigidas
            if _eh_operacao_financeira(c.get("name", ""), estado, c.get("args") or {})
        ]
        if estado.get("aprovacao_automatica") and exigidas and not financeiras:
            live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
            _adicionar_step(
                live,
                "gate",
                f"Gate: {', '.join(c['name'] for c in exigidas)} -> aprovado (automático)",
                phase="gate",
                tools=[c["name"] for c in exigidas],
                result="approved_auto",
            )
            _salvar_live_status(estado["session_id"], live)
            _registrar_io_por_id(
                estado,
                "gate_output",
                "Ações mutáveis aprovadas automaticamente (sessão autônoma): "
                + ", ".join(c["name"] for c in exigidas),
                metadata={"tools": [c["name"] for c in exigidas]},
            )
            return {
                "aprovacao": {
                    "status": "approved",
                    "aprovado": True,
                    "executar": True,
                    "automatico": True,
                    "tools": [c["name"] for c in exigidas],
                }
            }

        if not exigidas:
            # T132: decisão EXPLÍCITA — sem ferramentas mutáveis não há
            # broker a consultar; AposGate só falha fechado quando o estado
            # chega sem decisão alguma (corrupção de rota).
            return {"aprovacao": {"status": "not_required", "aprovado": True, "executar": True}}

        runtime = self._get_runtime()
        if not runtime:
            # Fail-closed: sem runtime não há trilha de política → não executa
            return _rejeitar_por_bloqueio(
                ultima,
                exigidas,
                {"status": "forbidden", "reason": "Runtime indisponível para gate."},
                estado,
            )

        aprovacao = runtime._registrar_execucao_aprovacao(estado, exigidas)

        # T122: se o broker já negou/vedou, não pede aprovação humana
        bloqueados = [d for d in aprovacao if str(d.get("status", "")).lower() in _STATUS_BLOQUEIO]
        if aprovacao and len(bloqueados) == len(aprovacao):
            primeiro = bloqueados[0]
            return _rejeitar_por_bloqueio(
                ultima,
                exigidas,
                {
                    "status": primeiro.get("status"),
                    "reason": primeiro.get("reason") or "Política negou a execução.",
                    "requests": aprovacao,
                },
                estado,
            )
        if not aprovacao:
            # Sem pedido de política → não há base para executar tool mutável
            return _rejeitar_por_bloqueio(
                ultima,
                exigidas,
                {"status": "forbidden", "reason": "Pedido de política não criado."},
                estado,
            )

        _registrar_io_por_id(
            estado,
            "gate_input",
            "Ações mutáveis solicitadas: " + ", ".join(c["name"] for c in exigidas),
            metadata={
                "tools": [c["name"] for c in exigidas],
                "execution_request_ids": [d.get("request_id") for d in aprovacao],
            },
        )

        decisao = interrupt(
            {
                "tipo": "aprovacao",
                "session_id": estado["session_id"],
                "turn": estado["current_turn"],
                "descricao": "Ações mutáveis solicitadas: "
                + ", ".join(c["name"] for c in exigidas),
                "execution_request_ids": [d.get("request_id") for d in aprovacao],
                "requests": aprovacao,
            }
        )

        # T122 pós-resume: status do broker prevalece sobre o clique humano
        if _status_bloqueia(decisao):
            return _rejeitar_por_bloqueio(ultima, exigidas, decisao, estado)

        # T132: o BANCO prevalece sobre o payload do resume — todos os
        # pedidos criados neste ciclo precisam estar `approved` no broker
        # (payload aprovado sem decisão registrada ⇒ bloqueado).
        ids_ciclo = [str(d.get("request_id")) for d in aprovacao if d.get("request_id")]
        motivo_broker = _verificar_decisao_broker(ids_ciclo)
        if motivo_broker:
            return _rejeitar_por_bloqueio(
                ultima,
                exigidas,
                {"status": "forbidden", "reason": motivo_broker, "requests": aprovacao},
                estado,
            )
        # Liga a decisão aprovada ao estado: FerramentaNode re-verifica por tool
        decisao = {**decisao, "execution_request_ids": ids_ciclo}

        _registrar_io_por_id(
            estado,
            "gate_output",
            f"Decisão humana: {'aprovado' if decisao.get('aprovado') else 'rejeitado'}",
            metadata={"decisao": decisao},
        )

        # Live status: gate step
        live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
        _adicionar_step(
            live,
            "gate",
            f"Gate: {', '.join(c['name'] for c in exigidas)} -> {'aprovado' if decisao.get('aprovado') else 'rejeitado'}",
            phase="gate",
            tools=[c["name"] for c in exigidas],
            result="approved" if decisao.get("aprovado") else "rejected",
        )
        _salvar_live_status(estado["session_id"], live)

        if not decisao.get("aprovado"):
            negadas = {c["name"] for c in exigidas}
            permitidas = [c for c in chamadas if c.get("name") not in negadas]
            revisada = AIMessage(
                content=ultima.content or "",
                tool_calls=permitidas,
                id=ultima.id,
            )
            if not permitidas:
                motivo = str(decisao.get("motivo") or decisao.get("reason") or "Ação rejeitada.")
                revisada = AIMessage(
                    content=f"Ação não autorizada: {motivo}",
                    tool_calls=[],
                    id=ultima.id,
                )
            return {"messages": [revisada], "aprovacao": decisao}

        # T124: payload editado no Inbox substitui args das tools aprovadas
        payload_editado = decisao.get("edited_payload")
        if isinstance(payload_editado, dict):
            args_novos = payload_editado.get("args")
            if isinstance(args_novos, dict):
                novas_chamadas = []
                for c in chamadas:
                    if c.get("name") in {x["name"] for x in exigidas}:
                        novas_chamadas.append({**c, "args": {**c.get("args", {}), **args_novos}})
                    else:
                        novas_chamadas.append(c)
                revisada = AIMessage(
                    content=ultima.content or "",
                    tool_calls=novas_chamadas,
                    id=ultima.id,
                )
                return {"messages": [revisada], "aprovacao": decisao}

        return {"aprovacao": {**decisao, "executar": True}}
