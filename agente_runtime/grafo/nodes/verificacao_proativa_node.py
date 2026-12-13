# TRACE: 008-alta-coesao-baixo-acoplamento | VerificacaoProativaNode: verificação proativa entre turnos do loop ReAct. | sha256:1531fb8d
# TRACE: 008-alta-coesao-baixo-acoplamento | VerificacaoProativaNode: verificação proativa entre turnos do ReAct | sha256:placeholder
"""VerificacaoProativaNode: verificação proativa entre turnos do loop ReAct.

Executa após cada chamada do AgenteNode (LLM) e antes do Gate/Ferramenta.
Se uma verificação falhar e ainda houver ciclos de correção, injeta um
turno de sistema com feedback para o agente corrigir antes de continuar.

Isso torna a verificação proativa dentro da sessão, não apenas no final.
"""

from __future__ import annotations

import logging
from typing import Any

from agente_runtime.grafo.nodes.base import BaseNode
from agente_runtime.grafo.output_filter import verificar_saida_llm
from agente_runtime.grafo.react_loop_helpers import (
    EstadoReact,
    _adicionar_step,
    _salvar_live_status,
)
from verificacao.servico_proativo import ServicoVerificacaoProativa

logger = logging.getLogger(__name__)


class VerificacaoProativaNode(BaseNode):
    """Nó de verificação proativa entre turnos do ReAct."""

    def __call__(self, estado: EstadoReact) -> dict[str, Any]:
        ultima = estado["messages"][-1]
        tem_tools = bool(getattr(ultima, "tool_calls", None))

        # Só verifica quando há uma resposta final do assistente (sem tool_calls)
        # ou quando há tool_calls (valida a intenção antes de executar).
        if not tem_tools and not getattr(ultima, "content", "").strip():
            return {}

        conteudo = str(getattr(ultima, "content", ""))
        session_id = estado["session_id"]
        turno = estado["current_turn"]

        # Recupera a sessão para acessar agent_template e state_data
        try:
            from agente_runtime.models import AgentSession

            sessao = AgentSession.objects.get(pk=session_id)
        except Exception:  # noqa: BLE001
            logger.exception(
                "[S:%s] Sessão não encontrada para verificação proativa", session_id[:8]
            )
            return {}

        servico = ServicoVerificacaoProativa()
        confs = servico._confs_verificacao(sessao.agent_template)
        if not confs:
            return {}

        live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
        falhas = 0

        for conf in confs:
            tipo = str(conf.get("tipo") or "")
            ref = str(conf.get("artefato_ref") or conf.get("descricao") or tipo)

            # Monta artefato conforme tipo
            artefato = conteudo
            if tipo == "custo_proximo_limite":
                artefato = {
                    "custo": float(estado.get("accumulated_cost", 0) or 0),
                    "limite": float(estado.get("budget_limit", 0) or 0),
                }
            elif tipo == "compliance_tenant":
                artefato = {
                    "tenant_id": estado.get("tenant_id", ""),
                    "acao": conf.get("acao", ""),
                    "plano_ativo": True,
                }

            # Verifica se ainda pode corrigir
            if not servico.pode_corrigir(sessao, tipo):
                _adicionar_step(
                    live,
                    "verificacao_proativa",
                    f"Verificador '{tipo}' esgotou ciclos ({servico.limite}); pulando.",
                    phase="verificacao_proativa",
                    tipo=tipo,
                    resultado="ciclos_esgotados",
                )
                continue

            try:
                status, detalhes = servico.verificar_artefato(sessao, turno, tipo, ref, artefato)
            except Exception:  # noqa: BLE001
                logger.exception("[S:%s] Verificador proativo %s falhou", session_id[:8], tipo)
                continue

            if status == "fail":
                falhas += 1
                motivo = (
                    (detalhes or {}).get("motivo", "")
                    if isinstance(detalhes, dict)
                    else str(detalhes)
                )
                _adicionar_step(
                    live,
                    "verificacao_proativa",
                    f"Verificador '{tipo}' falhou: {motivo}",
                    phase="verificacao_proativa",
                    tipo=tipo,
                    resultado="fail",
                    motivo=motivo,
                )

        _salvar_live_status(session_id, live)

        # Output filter: verifica se a resposta final do LLM contém padrões
        # de comprometimento por injeção indireta (issue #24). Se detectado,
        # bloqueia a entrega e injeta um turno de correção.
        if not tem_tools:
            conteudo_final = str(getattr(ultima, "content", ""))
            seguro, motivos_saida = verificar_saida_llm(conteudo_final)
            if not seguro:
                _adicionar_step(
                    live,
                    "verificacao_proativa",
                    "Output filter: resposta bloqueada por possível injeção "
                    f"indireta ({len(motivos_saida)} padrão(s))",
                    phase="verificacao_proativa",
                    tipo="output_filter",
                    resultado="bloqueado",
                    motivo=", ".join(motivos_saida),
                )
                _salvar_live_status(session_id, live)
                return {
                    "status": "RUNNING",
                    "verificacao_proativa_falhas": falhas + 1,
                    "output_filter_bloqueado": True,
                    "output_filter_motivos": motivos_saida,
                }

        # Se houve falhas e ainda há ciclos, o feedback já foi injetado no
        # state_data pelo servico.verificar_artefato. O agente vai reprocessar
        # no próximo turno com a mensagem de feedback.
        if falhas > 0:
            return {
                "status": "RUNNING",
                "verificacao_proativa_falhas": falhas,
            }

        return {}
