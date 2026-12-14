# TRACE: 008-alta-coesao-baixo-acoplamento | `GraphCache` — fingerprint → CompiledGraph | sha256:a4ef0868
"""GraphCache: Cache de grafo compilado por fingerprint de tools + model_builder.

Evita recompilação do StateGraph a cada sessão.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from langchain_core.tools import StructuredTool
from langgraph.graph import END, StateGraph

from agente_runtime.grafo.checkpointer import obter_checkpointer
from agente_runtime.grafo.nodes import (
    AgenteNode,
    AnonimizacaoNode,
    AposGateNode,
    DecidirNode,
    DecidirParaleloNode,
    DecidirReflexivoNode,
    DesanonimizacaoNode,
    FalhaFerramentaNode,
    FerramentaNode,
    GateNode,
    JoinNode,
    LimiteNode,
    ParallelNode,
    ReflexaoNode,
    VerificacaoProativaNode,
)
from agente_runtime.grafo.react_loop_helpers import EstadoReact


class RuntimeAtual:
    """Handle compartilhado que aponta para o runtime em execução.

    O grafo é cacheado por fingerprint e reaproveitado entre sessões, mas os
    nodes precisam do runtime **ativo** (para resolver o modelo). Antes o
    cache guardava um ``weakref`` ao runtime que compilou o grafo: quando
    outra sessão passava a usá-lo, o runtime antigo podia ser coletado no
    meio da execução e o node respondia "Runtime não disponível". O handle
    mantém a topologia em cache e rebinda para o runtime corrente a cada uso.
    """

    __slots__ = ("_runtime",)

    def __init__(self, runtime: Any = None) -> None:
        self._runtime = runtime

    def apontar(self, runtime: Any) -> None:
        """Atualiza o runtime que os nodes devem usar agora."""
        self._runtime = runtime

    def __call__(self) -> Any:
        """Retorna o runtime corrente (compatível com ``weakref.ref``)."""
        return self._runtime


class GraphCache:
    """Cache de grafos compilados indexado por fingerprint de tools + model_builder.

    Evita recompilação do StateGraph a cada sessão.
    """

    _grafo_cache: dict[str, tuple[Any, RuntimeAtual]] = {}  # fingerprint -> (grafo, handle)

    @classmethod
    def _fingerprint(
        cls,
        tools: list[StructuredTool],
        model_builder: Callable | None,
        blueprint: str = "react_loop",
    ) -> str:
        """Gera fingerprint determinístico baseado nos nomes das tools + model_builder + blueprint."""
        nomes = sorted(t.name for t in tools)
        tools_part = "|".join(nomes)
        builder_id = id(model_builder) if model_builder else "default"
        return hashlib.md5(f"{tools_part}::{builder_id}::{blueprint}".encode()).hexdigest()[:16]

    @classmethod
    def get_or_build(
        cls,
        tools: list[StructuredTool],
        runtime: Any,
        model_builder: Callable | None = None,
        blueprint: str = "react_loop",
    ) -> Any:
        """Retorna grafo compilado do cache, rebindado ao runtime corrente."""
        fingerprint = cls._fingerprint(tools, model_builder, blueprint)

        if fingerprint in cls._grafo_cache:
            cached_grafo, handle = cls._grafo_cache[fingerprint]
            handle.apontar(runtime)
            return cached_grafo

        handle = RuntimeAtual(runtime)
        grafo = cls._construir_grafo(tools, handle, blueprint=blueprint)
        cls._grafo_cache[fingerprint] = (grafo, handle)
        return grafo

    @classmethod
    def _construir_grafo(
        cls, tools: list[StructuredTool], runtime_handle, blueprint: str = "react_loop"
    ) -> Any:
        """Constrói o StateGraph com nodes class-based.

        Para ``blueprint="react_reflexivo"`` insere o nó de reflexão antes
        de encerrar, permitindo auto-avaliação e correção da resposta final.
        """

        # Instancia nodes (reutilizáveis: recebem o handle do runtime, não o
        # runtime em si, então o grafo pode ser cacheado entre sessões)
        agente_node = AgenteNode(tools, runtime_handle)
        gate_node = GateNode(tools, runtime_handle)
        ferramenta_node = FerramentaNode(tools, runtime_handle)
        apos_gate_node = AposGateNode(tools, runtime_handle)
        limite_node = LimiteNode(tools, runtime_handle)
        falha_tool_node = FalhaFerramentaNode(tools, runtime_handle)
        verificacao_proativa_node = VerificacaoProativaNode(tools, runtime_handle)
        anonimizacao_node = AnonimizacaoNode(tools, runtime_handle)
        desanonimizacao_node = DesanonimizacaoNode(tools, runtime_handle)

        if blueprint == "react_reflexivo":
            decidir_node = DecidirReflexivoNode(tools, runtime_handle)
            reflexao_node = ReflexaoNode(tools, runtime_handle)

            builder = StateGraph(EstadoReact)
            builder.add_node("agente", agente_node)
            builder.add_node("anonimizacao", anonimizacao_node)
            builder.add_node("desanonimizacao", desanonimizacao_node)
            builder.add_node("verificacao_proativa", verificacao_proativa_node)
            builder.add_node("gate", gate_node)
            builder.add_node("ferramenta", ferramenta_node)
            builder.add_node("reflexao", reflexao_node)
            builder.add_node("limite", limite_node)
            builder.add_node("falha_tool", falha_tool_node)

            builder.add_edge("__start__", "anonimizacao")
            builder.add_edge("anonimizacao", "agente")
            builder.add_edge("agente", "verificacao_proativa")
            builder.add_conditional_edges(
                "verificacao_proativa",
                lambda estado: (
                    "agente" if estado.get("verificacao_proativa_falhas", 0) > 0 else "decidir"
                ),
                {"agente": "agente", "decidir": "decidir"},
            )
            builder.add_node("decidir", decidir_node)
            builder.add_conditional_edges(
                "decidir",
                decidir_node,
                {
                    "gate": "gate",
                    "limite": "limite",
                    "reflexao": "reflexao",
                    "falha_tool": "falha_tool",
                    "__end__": END,
                },
            )
            builder.add_conditional_edges(
                "gate", apos_gate_node, {"ferramenta": "ferramenta", "__end__": END}
            )
            # Após reflexão: volta ao agente para correção, ou encerra.
            builder.add_conditional_edges(
                "reflexao",
                lambda estado: "agente" if estado.get("status") == "RUNNING" else END,
                {"agente": "agente", "__end__": END},
            )
            builder.add_edge("ferramenta", "desanonimizacao")
            builder.add_edge("desanonimizacao", "agente")
            builder.add_edge("limite", END)
            builder.add_edge("falha_tool", END)

        elif blueprint == "react_paralelo":
            decidir_node = DecidirParaleloNode(tools, runtime_handle)
            paralelo_node = ParallelNode(tools, runtime_handle)
            join_node = JoinNode(tools, runtime_handle)
            reflexao_node = ReflexaoNode(tools, runtime_handle)

            builder = StateGraph(EstadoReact)
            builder.add_node("agente", agente_node)
            builder.add_node("anonimizacao", anonimizacao_node)
            builder.add_node("desanonimizacao", desanonimizacao_node)
            builder.add_node("verificacao_proativa", verificacao_proativa_node)
            builder.add_node("gate", gate_node)
            builder.add_node("ferramenta", ferramenta_node)
            builder.add_node("paralelo", paralelo_node)
            builder.add_node("join", join_node)
            builder.add_node("reflexao", reflexao_node)
            builder.add_node("limite", limite_node)
            builder.add_node("falha_tool", falha_tool_node)

            builder.add_edge("__start__", "anonimizacao")
            builder.add_edge("anonimizacao", "agente")
            builder.add_edge("agente", "verificacao_proativa")
            builder.add_conditional_edges(
                "verificacao_proativa",
                lambda estado: (
                    "agente" if estado.get("verificacao_proativa_falhas", 0) > 0 else "decidir"
                ),
                {"agente": "agente", "decidir": "decidir"},
            )
            builder.add_node("decidir", decidir_node)
            builder.add_conditional_edges(
                "decidir",
                decidir_node,
                {
                    "gate": "gate",
                    "limite": "limite",
                    "reflexao": "reflexao",
                    "paralelo": "paralelo",
                    "join": "join",
                    "falha_tool": "falha_tool",
                    "__end__": END,
                },
            )
            builder.add_conditional_edges(
                "gate", apos_gate_node, {"ferramenta": "ferramenta", "__end__": END}
            )
            # Após reflexão: volta ao agente para correção, ou encerra.
            builder.add_conditional_edges(
                "reflexao",
                lambda estado: "agente" if estado.get("status") == "RUNNING" else END,
                {"agente": "agente", "__end__": END},
            )
            # Após paralelo: se ainda pendente, aguarda (join cuida); se terminou, volta ao agente.
            builder.add_conditional_edges(
                "paralelo",
                lambda estado: "join" if estado.get("status") == "WAITING_PARALLEL" else "agente",
                {"join": "join", "agente": "agente", "__end__": END},
            )
            # Após join: agregou resultados, volta ao agente para continuar.
            builder.add_edge("join", "agente")
            builder.add_edge("ferramenta", "desanonimizacao")
            builder.add_edge("desanonimizacao", "agente")
            builder.add_edge("limite", END)
            builder.add_edge("falha_tool", END)
        else:
            decidir_node = DecidirNode(tools, runtime_handle)
            reflexao_node = ReflexaoNode(tools, runtime_handle)

            builder = StateGraph(EstadoReact)
            builder.add_node("agente", agente_node)
            builder.add_node("anonimizacao", anonimizacao_node)
            builder.add_node("desanonimizacao", desanonimizacao_node)
            builder.add_node("gate", gate_node)
            builder.add_node("ferramenta", ferramenta_node)
            builder.add_node("verificacao_proativa", verificacao_proativa_node)
            builder.add_node("reflexao", reflexao_node)
            builder.add_node("limite", limite_node)
            builder.add_node("falha_tool", falha_tool_node)

            builder.add_edge("__start__", "anonimizacao")
            builder.add_edge("anonimizacao", "agente")
            # #24: o output filter precisa rodar no blueprint PADRÃO. Antes o
            # nó só existia em `react_reflexivo`/`react_paralelo`, então a
            # resposta comprometida era entregue no caminho mais usado.
            builder.add_edge("agente", "verificacao_proativa")
            builder.add_conditional_edges(
                "verificacao_proativa",
                lambda estado: (
                    "agente"
                    if estado.get("verificacao_proativa_falhas", 0) > 0
                    else decidir_node(estado)
                ),
                {
                    "agente": "agente",
                    "gate": "gate",
                    "limite": "limite",
                    "reflexao": "reflexao",
                    "falha_tool": "falha_tool",
                    "__end__": END,
                },
            )
            builder.add_conditional_edges(
                "gate", apos_gate_node, {"ferramenta": "ferramenta", "__end__": END}
            )
            # Após reflexão: volta ao agente para auto-correção, ou encerra.
            builder.add_conditional_edges(
                "reflexao",
                lambda estado: "agente" if estado.get("status") == "RUNNING" else END,
                {"agente": "agente", "__end__": END},
            )
            builder.add_edge("ferramenta", "desanonimizacao")
            builder.add_edge("desanonimizacao", "agente")
            builder.add_edge("limite", END)
            builder.add_edge("falha_tool", END)

        return builder.compile(checkpointer=obter_checkpointer())

    @classmethod
    def invalidate(cls, fingerprint: str | None = None) -> None:
        """Invalida cache (útil em testes ou deploy)."""
        if fingerprint:
            cls._grafo_cache.pop(fingerprint, None)
        else:
            cls._grafo_cache.clear()
