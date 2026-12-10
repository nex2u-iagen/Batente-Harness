# TRACE: 008-alta-coesao-baixo-acoplamento | `FerramentaNode` — execução tools + audit | sha256:76cde8b5
"""FerramentaNode: Executa tool_calls, registra ToolCallLog, AgentTraceEvent, live_status."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from langchain_core.messages import ToolMessage

from agente_runtime.grafo.isolar_conteudo import delimitar_conteudo_nao_confiavel
from agente_runtime.grafo.nodes.base import BaseNode
from agente_runtime.grafo.politica_guardrails import verificar_tool
from agente_runtime.grafo.react_loop_helpers import (
    EstadoReact,
    _adicionar_step,
    _autorizada_por_broker,
    _salvar_live_status,
)
from agente_runtime.services.anonimizacao import anonimizar_para_llm

logger = logging.getLogger(__name__)


def _envolver_saida_tool(nome: str, conteudo: str) -> str:
    """Envelopa a saída de uma tool como dado não confiável.

    Erros devolvidos pela tool também entram no envelope: a mensagem de erro
    pode carregar texto de terceiro (ex.: corpo de erro de uma API).
    """
    return delimitar_conteudo_nao_confiavel(conteudo, f"tool_{nome}"[:40])


class FerramentaNode(BaseNode):
    """Node que executa as tool_calls inline na thread principal."""

    def __call__(self, estado: EstadoReact) -> dict[str, Any]:
        # T122 fail-closed: gate/decisão bloqueando → zero execução
        aprovacao = estado.get("aprovacao")
        if aprovacao:
            status = str(aprovacao.get("status") or "").lower()
            if status in {"denied", "forbidden", "not_found"}:
                return self._bloquear(estado, aprovacao)
            if aprovacao.get("executar") is False:
                return self._bloquear(estado, aprovacao)
            if not aprovacao.get("aprovado", True):
                return self._bloquear(estado, aprovacao)

        ultima = estado["messages"][-1]
        chamadas = list(getattr(ultima, "tool_calls", None) or [])
        por_nome = {t.name: t for t in self.tools}
        respostas = []
        live = estado.setdefault("live_status", {"phase": "idle", "steps": []})

        for chamada in chamadas:
            nome = chamada.get("name", "")
            args = chamada.get("args", {})
            id_chamada = chamada.get("id", f"call_{uuid.uuid4().hex[:12]}")
            thought_signature = chamada.get("thought_signature")
            ferramenta = por_nome.get(nome)
            inicio_tool = time.monotonic()

            # Guardrail de Política de IA: verificar tool antes do broker.
            # Só aplica quando a tool existe no catálogo do node; se a tool nao
            # existe, o fluxo normal ja trata ("Ferramenta nao encontrada").
            politica = estado.get("politica_ia") or {}
            categoria_tool = None
            ok_politica, motivo_politica = True, ""
            if ferramenta is not None:
                categoria_tool = (getattr(ferramenta, "metadata", None) or {}).get("tool_category")
                ok_politica, motivo_politica = verificar_tool(estado, nome, categoria_tool)
            if not ok_politica:
                conteudo = f"Execução bloqueada: {motivo_politica}"
                logger.warning(
                    "[S:%s] TOOL BLOQUEADA (política IA) | %s | %s",
                    estado["session_id"][:8],
                    nome,
                    motivo_politica,
                )
                _adicionar_step(
                    live,
                    "tool",
                    f"Bloqueou {nome} -> denied (política IA: {motivo_politica})",
                    phase="tool",
                    tool_name=nome,
                    result="denied",
                )
                respostas.append(
                    ToolMessage(
                        content=conteudo,
                        tool_call_id=id_chamada,
                        name=nome,
                    )
                )
                continue

            # T132: decisão do broker é obrigatória ANTES de invocar (fail-closed)
            autorizada, motivo_bloqueio = _autorizada_por_broker(estado, nome)
            resultado_eh_erro = False
            # Mensagens de controle nascem no harness (não em terceiros) e
            # ficam fora do envelope de conteúdo não confiável.
            eh_controle = False

            if not autorizada:
                conteudo = f"Execução bloqueada: {motivo_bloqueio}"
                eh_controle = True
                logger.warning(
                    "[S:%s] TOOL BLOQUEADA (broker) | %s | %s",
                    estado["session_id"][:8],
                    nome,
                    motivo_bloqueio,
                )
            elif ferramenta is None:
                conteudo = f"Ferramenta não encontrada: {nome}"
                resultado_eh_erro = True
                eh_controle = True
            else:
                is_mcp_tool = nome.startswith("mcp_") or nome.startswith("mcp.")
                is_skill_tool = "skill" in nome.lower()
                is_a2a_tool = nome.startswith("a2a_") or "delegar" in nome.lower()
                if is_mcp_tool:
                    label_tool = f"Acessando MCP: {nome}"
                elif is_skill_tool:
                    label_tool = f"Acessando skill: {nome}"
                elif is_a2a_tool:
                    label_tool = f"Acessando agente (A2A): {nome}"
                else:
                    label_tool = f"Acessando ferramenta: {nome}"
                _adicionar_step(
                    live,
                    "tool_call",
                    label_tool,
                    phase="tool",
                    tool_name=nome,
                )
                _salvar_live_status(estado["session_id"], live)
                try:
                    resultado = ferramenta.invoke(args)
                    resultado_eh_erro = isinstance(resultado, dict) and "erro" in resultado
                    conteudo = resultado if isinstance(resultado, str) else str(resultado)

                    # ── Anonimização PII antes de enviar para LLM externo ──
                    # Se há dados sensíveis e o provedor é externo, anonimiza
                    # o conteúdo para que o LLM nunca receba PII em texto plano.
                    politica = estado.get("politica_ia") or {}
                    rede_externa = politica.get("rede_externa_permitida", False)
                    dados_sensiveis_externo = politica.get(
                        "dados_sensiveis_externo_permitido", False
                    )
                    _anonimizacao_obrigatoria = politica.get("anonimizacao_obrigatoria", False)

                    if rede_externa or dados_sensiveis_externo:
                        from agente_runtime.services.anonimizacao import detectar_pii

                        pii_encontrada = detectar_pii(conteudo)
                        if pii_encontrada:
                            sessao_id = estado.get("session_id", "")
                            if sessao_id:
                                anon = anonimizar_para_llm(conteudo, sessao_id)
                                conteudo = anon["texto_anonimizado"]
                                # Guarda o mapa no state_data para exibição interna (nunca para o LLM)
                                mapa_existente = estado.get("mapa_anonimizacao", {})
                                mapa_existente[sessao_id] = anon["mapa_desmascaramento"]
                                estado["mapa_anonimizacao"] = mapa_existente
                                logger.info(
                                    "[S:%s] PII anonimizada antes do LLM | %s | %d campos",
                                    estado["session_id"][:8],
                                    nome,
                                    len(pii_encontrada),
                                )
                except Exception as exc:  # noqa: BLE001
                    conteudo = f"Erro ao executar {nome}: {exc}"
                    resultado_eh_erro = True

            duracao_tool = int((time.monotonic() - inicio_tool) * 1000)

            # Log da execução
            is_mcp = nome.startswith("mcp_") or nome.startswith("mcp.")
            tag_tool = "MCP" if is_mcp else "TOOL"
            logger.info(
                "[S:%s] %s %s | %dms | args=%s | resultado=%d chars",
                estado["session_id"][:8],
                tag_tool,
                nome,
                duracao_tool,
                str(args)[:100],
                len(conteudo),
            )

            # Live status: tool step
            if conteudo.startswith("Execução bloqueada"):
                status_tool = "denied"
            elif (
                resultado_eh_erro
                or "erro" in conteudo.lower()
                or "não encontrada" in conteudo.lower()
            ):
                status_tool = "erro"
            else:
                status_tool = "ok"
            _adicionar_step(
                live,
                "tool",
                f"Executou {nome} -> {status_tool} ({len(conteudo)} chars)",
                phase="tool",
                tool_name=nome,
                duration_ms=duracao_tool,
                result_chars=len(conteudo),
                result_preview=conteudo[:150],
                result=status_tool,
            )
            _salvar_live_status(estado["session_id"], live)

            # ToolMessage com thought_signature (Gemini). A saída da tool é
            # dado não confiável (pode vir de API/arquivo/terceiro): vai
            # dentro do envelope para não competir com o system prompt.
            # Mensagens de controle do próprio harness ficam de fora.
            conteudo_msg = conteudo if eh_controle else _envolver_saida_tool(nome, conteudo)
            tool_msg_kwargs = {
                "content": conteudo_msg,
                "tool_call_id": id_chamada,
                "name": nome,
            }
            if thought_signature:
                tool_msg_kwargs["additional_kwargs"] = {"thought_signature": thought_signature}

            respostas.append(ToolMessage(**tool_msg_kwargs))

        return {"messages": respostas}

    def _bloquear(self, estado: EstadoReact, aprovacao: dict) -> dict[str, Any]:
        """Responde às tools com bloqueio sem invocar nenhuma (T122)."""
        ultima = estado["messages"][-1]
        chamadas = list(getattr(ultima, "tool_calls", None) or [])
        live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
        motivo = str(
            aprovacao.get("reason")
            or aprovacao.get("motivo")
            or aprovacao.get("status")
            or "bloqueado"
        )
        respostas = []
        for chamada in chamadas:
            nome = chamada.get("name", "")
            id_chamada = chamada.get("id", f"call_{uuid.uuid4().hex[:12]}")
            _adicionar_step(
                live,
                "tool",
                f"Bloqueou {nome} -> denied ({motivo})",
                phase="tool",
                tool_name=nome,
                result="denied",
            )
            respostas.append(
                ToolMessage(
                    content=f"Execução bloqueada: {motivo}",
                    tool_call_id=id_chamada,
                    name=nome,
                )
            )
        _salvar_live_status(estado["session_id"], live)
        logger.warning(
            "[S:%s] TOOL BLOQUEADA pelo gate/broker | %s | motivo=%s",
            estado["session_id"][:8],
            ", ".join(c.get("name", "") for c in chamadas),
            motivo,
        )
        return {"messages": respostas}
