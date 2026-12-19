# TRACE: 008-alta-coesao-baixo-acoplamento | `FerramentaNode` — execução tools + audit | sha256:ddedd2ec
"""FerramentaNode: Executa tool_calls, registra ToolCallLog, AgentTraceEvent, live_status."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ValidationError

from agente_runtime.grafo.isolar_conteudo import delimitar_conteudo_nao_confiavel
from agente_runtime.grafo.nodes.base import BaseNode
from agente_runtime.grafo.politica_guardrails import verificar_autorizacao_tool
from agente_runtime.grafo.react_loop_helpers import (
    EstadoReact,
    _adicionar_step,
    _autorizada_por_broker,
    _salvar_live_status,
)
from agente_runtime.services.anonimizacao import anonimizar_para_llm
from permissoes.sandbox import SandboxIndisponivel, obter_sandbox

logger = logging.getLogger(__name__)

# Marcadores que o LLM vê no ToolMessage — o system prompt ensina a interpretá-los.
_PREFIXO_SUCESSO = "[resultado da ferramenta: SUCESSO]"
_PREFIXO_ERRO = "[resultado da ferramenta: ERRO]"

# Status de aprovação que significam bloqueio (T122 fail-closed).
_STATUS_BLOQUEIO = {"denied", "forbidden", "not_found"}

# Categorias/risco que exigem execução isolada quando a política do tenant
# marca micro-VM ou execução isolada (issue #9). Categoria desconhecida
# (``None``) é fail-closed: MCP/REST sem metadados não roda inline.
_CATEGORIAS_SENSIVEIS = frozenset({"escrita", "exclusao", "sistema"})
_RISCOS_SENSIVEIS = frozenset({"alto", "critico"})


def _formatar_erro_validacao(exc: ValidationError) -> str:
    """Resume uma ``ValidationError`` em uma linha legível para o LLM."""
    detalhes = "; ".join(
        f"{'.'.join(str(p) for p in erro.get('loc', ())) or 'args'}: {erro.get('msg', '')}"
        for erro in exc.errors()[:5]
    )
    return detalhes or str(exc)


def _validar_args_ferramenta(ferramenta, args: dict) -> tuple[bool, str]:
    """Valida os argumentos contra o schema Pydantic da tool antes de executar.

    Fail-closed na validação: quando o schema é um ``BaseModel`` e os
    argumentos não batem, a tool não é invocada e o erro volta ao LLM com
    motivo legível. Schemas em dict (alguns MCP) ficam para o LangChain
    validar; a exceção resultante também é tratada como erro da tool.

    Tools que são ``BaseTool`` do LangChain já validam em ``_parse_input``
    antes de executar; validar aqui construiria o mesmo modelo duas vezes.

    Returns:
        ``(True, "")`` quando os args são válidos ou o schema não é BaseModel;
        ``(False, motivo)`` quando a validação falha.
    """
    schema = getattr(ferramenta, "args_schema", None)
    if schema is None or not isinstance(schema, type) or not issubclass(schema, BaseModel):
        return True, ""
    if isinstance(ferramenta, BaseTool):
        return True, ""
    try:
        schema(**args)
    except ValidationError as exc:
        return False, _formatar_erro_validacao(exc)
    except Exception as exc:  # noqa: BLE001 — schema exotico nao derruba a execucao
        return False, str(exc)
    return True, ""


def _motivo_bloqueio_aprovacao(aprovacao: dict | None) -> str:
    """Motivo do bloqueio vindo do gate/decisão, ou ``""`` quando liberado."""
    if not aprovacao:
        return ""
    status = str(aprovacao.get("status") or "").lower()
    bloqueado = (
        status in _STATUS_BLOQUEIO
        or aprovacao.get("executar") is False
        or not aprovacao.get("aprovado", True)
    )
    if not bloqueado:
        return ""
    return str(
        aprovacao.get("reason") or aprovacao.get("motivo") or aprovacao.get("status") or "bloqueado"
    )


class FerramentaNode(BaseNode):
    """Node que executa as tool_calls inline na thread principal."""

    def __call__(self, estado: EstadoReact) -> dict[str, Any]:
        # T122 fail-closed: gate/decisão bloqueando → zero execução
        motivo_bloqueio = _motivo_bloqueio_aprovacao(estado.get("aprovacao"))
        if motivo_bloqueio:
            return self._bloquear(estado, motivo_bloqueio)

        ultima = estado["messages"][-1]
        chamadas = list(getattr(ultima, "tool_calls", None) or [])
        por_nome = {t.name: t for t in self.tools}
        respostas = []
        live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
        falhas = dict(estado.get("falhas_tool") or {})

        for chamada in chamadas:
            respostas.append(self._executar_chamada(chamada, por_nome, estado, live, falhas))

        # Uma gravação por execução do node: os steps já estão todos em ``live``.
        _salvar_live_status(estado["session_id"], live)
        return {"messages": respostas, "falhas_tool": falhas}

    # ── Execução de uma tool call ────────────────────────────────────────

    def _executar_chamada(
        self,
        chamada: dict,
        por_nome: dict[str, Any],
        estado: EstadoReact,
        live: dict,
        falhas: dict[str, int],
    ) -> ToolMessage:
        """Executa uma tool call e devolve a ``ToolMessage`` correspondente."""
        nome = chamada.get("name", "")
        args = chamada.get("args", {})
        id_chamada = chamada.get("id", f"call_{uuid.uuid4().hex[:12]}")
        thought_signature = chamada.get("thought_signature")
        ferramenta = por_nome.get(nome)
        inicio_tool = time.monotonic()

        # Guardrail de Política de IA: verificar tool antes do broker.
        # Só aplica quando a tool existe no catálogo do node; se a tool nao
        # existe, o fluxo normal ja trata ("Ferramenta nao encontrada").
        bloqueio_politica = self._bloqueio_de_politica(estado, ferramenta, nome, live)
        if bloqueio_politica:
            return ToolMessage(content=bloqueio_politica, tool_call_id=id_chamada, name=nome)

        # T132: decisão do broker é obrigatória ANTES de invocar (fail-closed)
        autorizada, motivo_bloqueio = _autorizada_por_broker(estado, nome)
        resultado_eh_erro = False

        if not autorizada:
            conteudo = f"Execução bloqueada: {motivo_bloqueio}"
            logger.warning(
                "[S:%s] TOOL BLOQUEADA (broker) | %s | %s",
                estado["session_id"][:8],
                nome,
                motivo_bloqueio,
            )
        elif ferramenta is None:
            conteudo = f"Ferramenta não encontrada: {nome}"
            resultado_eh_erro = True
        else:
            categoria_tool = (getattr(ferramenta, "metadata", None) or {}).get("tool_category")
            conteudo, resultado_eh_erro = self._executar_ferramenta(
                ferramenta, args, estado, live, nome, categoria_tool
            )

        duracao_tool = int((time.monotonic() - inicio_tool) * 1000)
        self._logar_execucao(estado, nome, args, conteudo, duracao_tool)
        # Trilha financeira: conclui a transação aprovada pelo humano com o
        # resultado real. A função só age quando existe transação aprovada
        # para a sessão/ferramenta; bloqueios, tool inexistente e falha real
        # fecham a trilha como falha em vez de deixá-la presa em "aprovada".
        self._registrar_resultado_financeiro(
            estado, nome, sucesso=autorizada and not resultado_eh_erro, resumo=conteudo
        )

        # Live status: tool step. O status vem do sinal explícito, nunca de
        # heurística sobre o texto (um sucesso pode citar "erro").
        if conteudo.startswith("Execução bloqueada"):
            status_tool = "denied"
        elif resultado_eh_erro:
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

        # Contador de falhas por tool (política de encerramento).
        # Só erro da própria tool conta; bloqueio (denied) não é falha.
        if resultado_eh_erro:
            falhas[nome] = int(falhas.get(nome, 0)) + 1
        elif status_tool == "ok":
            falhas[nome] = 0

        # Status explícito para o LLM: o system prompt ensina a interpretar
        # SUCESSO/ERRO e a decidir entre corrigir, pedir revisão humana ou
        # aceitar o encerramento. Em erro, a contagem segue na mensagem.
        if resultado_eh_erro:
            limite_falhas = int(estado.get("max_falhas_tool", 3) or 3)
            conteudo_llm = f"{_PREFIXO_ERRO} (falha {falhas[nome]}/{limite_falhas})\n{conteudo}"
        elif status_tool == "ok":
            # Envelopa saída de tool (conteúdo externo) para prevenir injeção indireta.
            # Mensagens de controle do harness (bloqueio, erro, não encontrada)
            # ficam fora do envelope.
            conteudo_envelopado = delimitar_conteudo_nao_confiavel(
                conteudo, origem=f"tool_{nome}", limite=4000
            )
            conteudo_llm = f"{_PREFIXO_SUCESSO}\n{conteudo_envelopado}"
        else:
            conteudo_llm = conteudo

        mensagem_kwargs = {
            "content": conteudo_llm,
            "tool_call_id": id_chamada,
            "name": nome,
        }
        if thought_signature:
            mensagem_kwargs["additional_kwargs"] = {"thought_signature": thought_signature}
        return ToolMessage(**mensagem_kwargs)

    def _registrar_resultado_financeiro(
        self, estado: EstadoReact, nome: str, *, sucesso: bool, resumo: str
    ) -> None:
        """Fecha a transação financeira da sessão (best-effort)."""
        try:
            from auditoria.services.financeiro import registrar_resultado

            registrar_resultado(
                session_id=estado.get("session_id"),
                nome_tool=nome,
                sucesso=sucesso,
                resumo_resultado=resumo,
            )
        except Exception as exc:  # noqa: BLE001 — auditoria não derruba execução
            logger.warning("Falha ao registrar resultado financeiro de %s: %s", nome, exc)

    def _executar_ferramenta(
        self,
        ferramenta,
        args: dict,
        estado: EstadoReact,
        live: dict,
        nome: str,
        categoria_tool: str | None = None,
    ) -> tuple[str, bool]:
        """Pré-valida, invoca e anonimiza; devolve ``(conteudo, erro)``."""
        _adicionar_step(
            live,
            "tool_call",
            self._rotulo_tool(nome),
            phase="tool",
            tool_name=nome,
        )
        # Grava antes da invocação para a UI mostrar o que está rodando
        # enquanto tools demoradas executam.
        _salvar_live_status(estado["session_id"], live)

        valido, motivo_validacao = _validar_args_ferramenta(ferramenta, args)
        if not valido:
            _adicionar_step(
                live,
                "tool_validacao",
                f"Validação falhou em {nome}: {motivo_validacao[:200]}",
                phase="tool",
                tool_name=nome,
                result="erro_validacao",
            )
            return f"Erro de validação de argumentos em {nome}: {motivo_validacao}", True

        # ── Política de IA: sandbox obrigatório (fail-closed) ──────────
        # Quando o tenant exige micro-VM ou execução isolada, uma tool
        # sensível NÃO roda inline. Só é invocada se declarar explicitamente
        # suporte a sandbox (``metadata["sandbox_nativo"]``); caso contrário
        # a execução é recusada. Anteriormente o provedor era apenas
        # validado e a tool rodava inline, com log falso de "executada em
        # sandbox" (issue #9).
        metadata_tool = getattr(ferramenta, "metadata", None) or {}
        risco_tool = metadata_tool.get("tool_risco")
        sandbox_obrigatorio, tipo_sandbox = self._verificar_sandbox_obrigatorio(
            estado, categoria_tool, risco_tool
        )
        if sandbox_obrigatorio:
            try:
                sandbox = obter_sandbox()
                if tipo_sandbox == "microvm":
                    from permissoes.sandbox_microvm import SandboxMicroVM

                    if not isinstance(sandbox, SandboxMicroVM):
                        raise SandboxIndisponivel(
                            "Política exige microVM mas provedor ativo não é microVM"
                        )
            except SandboxIndisponivel as exc:
                _adicionar_step(
                    live,
                    "tool",
                    f"Bloqueou {nome} -> denied (sandbox obrigatório indisponível: {exc})",
                    phase="tool",
                    tool_name=nome,
                    result="denied",
                )
                return (
                    f"Execução bloqueada: sandbox obrigatório não disponível ({exc})",
                    True,
                )

            if not metadata_tool.get("sandbox_nativo"):
                motivo = (
                    f"política exige execução isolada ({tipo_sandbox}) e a tool "
                    f"'{nome}' não declara suporte a sandbox"
                )
                logger.warning(
                    "[S:%s] TOOL BLOQUEADA (sandbox exigido) | %s | %s",
                    estado["session_id"][:8],
                    nome,
                    motivo,
                )
                _adicionar_step(
                    live,
                    "tool",
                    f"Bloqueou {nome} -> denied ({motivo})",
                    phase="tool",
                    tool_name=nome,
                    result="denied",
                )
                return f"Execução bloqueada: {motivo}", True

            logger.info(
                "[S:%s] TOOL EXECUTADA EM SANDBOX NATIVO | %s | tipo=%s",
                estado["session_id"][:8],
                nome,
                tipo_sandbox,
            )

        try:
            resultado = ferramenta.invoke(args)
            resultado_eh_erro = isinstance(resultado, dict) and "erro" in resultado
            conteudo = resultado if isinstance(resultado, str) else str(resultado)
            return self._anonimizar(conteudo, estado, nome), resultado_eh_erro
        except ValidationError as exc:
            # ``BaseTool`` valida em ``_parse_input``; a mensagem é a mesma da
            # pré-validação, só que emitida pelo próprio LangChain.
            _adicionar_step(
                live,
                "tool_validacao",
                f"Validação falhou em {nome}",
                phase="tool",
                tool_name=nome,
                result="erro_validacao",
            )
            return (
                f"Erro de validação de argumentos em {nome}: {_formatar_erro_validacao(exc)}",
                True,
            )
        except Exception as exc:  # noqa: BLE001
            return f"Erro ao executar {nome}: {exc}", True

    # ── Etapas auxiliares ────────────────────────────────────────────────

    def _bloqueio_de_politica(self, estado: EstadoReact, ferramenta, nome: str, live: dict) -> str:
        """Conteúdo do bloqueio por política de IA, ou ``""`` se liberado."""
        if ferramenta is None:
            return ""
        metadata_tool = getattr(ferramenta, "metadata", None) or {}
        ok_politica, motivo_politica = verificar_autorizacao_tool(estado, nome, metadata_tool)
        if ok_politica:
            return ""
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
        return f"Execução bloqueada: {motivo_politica}"

    def _verificar_sandbox_obrigatorio(
        self,
        estado: EstadoReact,
        categoria: str | None,
        risco: str | None = None,
    ) -> tuple[bool, str]:
        """Verifica se a política do tenant exige sandbox para esta tool.

        Retorna ``(obrigatorio, tipo_sandbox)``:
        - ``tipo_sandbox = "microvm"`` quando ``micro_vm_obrigatorio=True`` e a
          tool é sensível (categoria escrita/exclusão/sistema, risco
          alto/crítico ou categoria desconhecida).
        - ``tipo_sandbox = "docker"`` quando ``execucao_isolada=True`` e a tool
          é sensível pela mesma regra.
        - ``tipo_sandbox = ""`` quando não é obrigatório.

        Tools de leitura/baixo risco continuam inline: a política fala de
        execução isolada para ações sensíveis, não para toda leitura.
        """
        politica = estado.get("politica_ia") or {}
        sensivel = (
            categoria in _CATEGORIAS_SENSIVEIS
            or categoria is None
            or (risco or "").lower() in _RISCOS_SENSIVEIS
        )
        if not sensivel:
            return False, ""

        if politica.get("micro_vm_obrigatorio"):
            return True, "microvm"

        if politica.get("execucao_isolada"):
            return True, "docker"

        return False, ""

    @staticmethod
    def _rotulo_tool(nome: str) -> str:
        """Rótulo humano do step conforme a origem da tool."""
        if nome.startswith("mcp_") or nome.startswith("mcp."):
            return f"Acessando MCP: {nome}"
        if "skill" in nome.lower():
            return f"Acessando skill: {nome}"
        if nome.startswith("a2a_") or "delegar" in nome.lower():
            return f"Acessando agente (A2A): {nome}"
        return f"Acessando ferramenta: {nome}"

    @staticmethod
    def _logar_execucao(
        estado: EstadoReact, nome: str, args: dict, conteudo: str, duracao_tool: int
    ) -> None:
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

    @staticmethod
    def _anonimizar(conteudo: str, estado: EstadoReact, nome: str) -> str:
        """Anonimiza PII antes de o conteúdo chegar a um LLM externo."""
        politica = estado.get("politica_ia") or {}
        rede_externa = politica.get("rede_externa_permitida", False)
        dados_sensiveis_externo = politica.get("dados_sensiveis_externo_permitido", False)
        if not (rede_externa or dados_sensiveis_externo):
            return conteudo

        from agente_runtime.services.anonimizacao import detectar_pii

        pii_encontrada = detectar_pii(conteudo)
        if not pii_encontrada:
            return conteudo
        sessao_id = estado.get("session_id", "")
        if not sessao_id:
            return conteudo
        anon = anonimizar_para_llm(conteudo, sessao_id)
        # Guarda o mapa no state_data para exibição interna (nunca para o LLM).
        mapa_existente = estado.get("mapa_anonimizacao", {})
        mapa_existente[sessao_id] = anon["mapa_desmascaramento"]
        estado["mapa_anonimizacao"] = mapa_existente
        logger.info(
            "[S:%s] PII anonimizada antes do LLM | %s | %d campos",
            estado["session_id"][:8],
            nome,
            len(pii_encontrada),
        )
        return anon["texto_anonimizado"]

    def _bloquear(self, estado: EstadoReact, motivo: str) -> dict[str, Any]:
        """Responde às tools com bloqueio sem invocar nenhuma (T122)."""
        ultima = estado["messages"][-1]
        chamadas = list(getattr(ultima, "tool_calls", None) or [])
        live = estado.setdefault("live_status", {"phase": "idle", "steps": []})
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
