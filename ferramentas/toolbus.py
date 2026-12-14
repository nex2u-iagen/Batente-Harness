# TRACE: 008-alta-coesao-baixo-acoplamento | Core ToolBus: registry global, execução com allowlist, auditoria | sha256:ed7f2861
"""ToolBus: barramento de ferramentas do agente.

Converte ferramentas (built-in, dados, supervisão, MCP) em tools LangChain
com schema Pydantic, impõe a allowlist do agente em código e audita cada
chamada via ``ToolCallLog`` + ``AgentTraceEvent`` + ``CustoRecurso``.

Padrão: ``prompt sugere, código impõe`` — o LLM propõe o nome e os
argumentos da ferramenta, mas a allowlist e o gate de aprovação vivem aqui.

T130: ``ToolEspec`` é o contrato do catálogo único — toda tool tem
``esquema``, ``categoria``, ``risco`` e ``escopo`` (ver ``ferramentas.catalogo``).

Regras de allowlist (T131: mesma regra para TODAS as fontes):
  - ``HARNESS_TOOLS`` (built-in + deterministicas) = SEMPRE ativas, nao
    aparecem na UI, nao sao auditadas como "selecionadas".
  - Allowlist vazia = apenas HARNESS_TOOLS.
  - Allowlist nao-vazia = HARNESS_TOOLS + ferramentas listadas.
  - REST e plugins seguem a MESMA regra via :func:`ferramenta_permitida`
    (imposta em ``montar_tools()`` no bind e re-checada na execucao).
  - MCP fica fora desta regra: escopo = servidor vinculado ao agente (M2M);
    nao ha UI de selecao de tools MCP (decisao registrada na T131).
"""

from __future__ import annotations

import dataclasses
import logging
import time
from collections.abc import Callable

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


# ── Harness tools: SEMPRE ativas, nunca no UI ──────────────────────────────
# Estas tools sao infraestrutura do harness e NAO devem ser apresentadas
# ao usuario para selecao. Estao sempre disponiveis para todos os agentes.
# T130: apenas nomes com spec registrada (HARNESS_TOOLS ⊆ catálogo).
#   - removidos `verificacao_execucao`/`llm_as_judge` (kit de allowlist, sem spec);
#   - removidos `formatar_texto`/`contar_palavras`/`extrair_regex`/`truncar_texto`
#     (registradas só em `ferramentas/nativos/tier3/`, pacote ainda não ligado
#     ao registro ativo — re-adicionar quando `ferramentas/nativos` for importado).
HARNESS_TOOLS: frozenset[str] = frozenset(
    {
        # Built-in de infraestrutura
        "file_skill_office",
        "web_skill",
        "comm_skill",
        "analise_sql",
        "gerar_visualizacao",
        "supervisao_departamento",
        # Deterministicas (utilitarios internos)
        "data_hora_atual",
        "calcular",
    }
)


class FerramentaNaoEncontrada(Exception):
    """Ferramenta não registrada no ToolBus."""


class FerramentaNaoPermitida(Exception):
    """Ferramenta fora da allowlist do agente."""


class ArgumentosInvalidos(Exception):
    """Argumentos inválidos para a ferramenta."""


# ── Risco (T130): taxonomia única do catálogo ──────────────────────────────
RISCO_BAIXO = "baixo"
RISCO_MEDIO = "medio"
RISCO_ALTO = "alto"

_FONTES_EXTERNAS = frozenset({"rest", "mcp", "plugin", "a2a"})


def classificar_risco(categoria: str = "", requer_aprovacao: bool = False) -> str:
    """Classifica o risco de uma ferramenta (T130).

    Regras:
      - Exigência de aprovação humana ⇒ ``alto`` (ação mutável/irreversível).
      - Fonte externa ou dinâmica (REST, MCP, plugin) ⇒ ``medio``.
      - Demais (built-in, nativas, dados, supervisão) ⇒ ``baixo``.

    Args:
        categoria: Categoria da tool (``plugin:nome`` é normalizado para ``plugin``).
        requer_aprovacao: Se a execução exige aprovação humana.

    Returns:
        ``"baixo"``, ``"medio"`` ou ``"alto"``.
    """
    if requer_aprovacao:
        return RISCO_ALTO
    fonte = (categoria or "").split(":", 1)[0]
    if fonte in _FONTES_EXTERNAS:
        return RISCO_MEDIO
    return RISCO_BAIXO


@dataclasses.dataclass(frozen=True)
class ToolEspec:
    """Contrato de uma ferramenta do ToolBus (schema, categoria, risco e escopo)."""

    nome: str
    descricao: str
    esquema: type
    funcao: Callable
    categoria: str = "builtin"
    requer_aprovacao: bool = False
    escopo: tuple[str, ...] = ("tenant", "department")
    risco: str = RISCO_BAIXO

    def validar(self, kwargs: dict) -> BaseModel:
        """Valida os argumentos contra o schema Pydantic."""
        try:
            return self.esquema(**kwargs)
        except ValidationError as exc:
            raise ArgumentosInvalidos(str(exc.errors())) from exc


_REGISTRO: dict[str, ToolEspec] = {}


def registrar_tool(
    *,
    nome: str,
    descricao: str,
    esquema: type,
    categoria: str = "builtin",
    requer_aprovacao: bool = False,
    escopo: tuple[str, ...] = ("tenant", "department"),
    risco: str | None = None,
):
    """Registra uma ferramenta no ToolBus global (decorator).

    Args:
        risco: ``"baixo"``/``"medio"``/``"alto"``. Quando omitido, é derivado
            de ``categoria`` e ``requer_aprovacao`` via :func:`classificar_risco`.
    """

    def deco(funcao: Callable):
        spec = ToolEspec(
            nome=nome,
            descricao=descricao,
            esquema=esquema,
            funcao=funcao,
            categoria=categoria,
            requer_aprovacao=requer_aprovacao,
            escopo=tuple(escopo),
            risco=risco if risco is not None else classificar_risco(categoria, requer_aprovacao),
        )
        _REGISTRO[nome] = spec
        logger.info("Tool registrada: %s (categoria=%s risco=%s)", nome, categoria, spec.risco)
        return funcao

    return deco


def obter_ferramenta(nome: str) -> ToolEspec:
    """Retorna a ferramenta registrada pelo nome."""
    try:
        return _REGISTRO[nome]
    except KeyError as exc:
        raise FerramentaNaoEncontrada(f"Ferramenta {nome} não encontrada.") from exc


def listar_ferramentas() -> list[ToolEspec]:
    """Lista todas as ferramentas registradas (ordenadas por nome)."""
    return sorted(_REGISTRO.values(), key=lambda t: t.nome)


def nomes_disponiveis() -> list[str]:
    """Nomes de todas as ferramentas para a allowlist da UI."""
    return [t.nome for t in listar_ferramentas()]


def ferramenta_permitida(nome: str, allowlist: list[str] | None) -> bool:
    """Regra unica de allowlist para todas as fontes (T131).

    - ``HARNESS_TOOLS`` sempre passam.
    - Allowlist vazia/ausente: apenas ``HARNESS_TOOLS``.
    - Allowlist nao-vazia: ``HARNESS_TOOLS`` + nomes listados.

    Args:
        nome: Nome da ferramenta (``rest_*``, ``plugin_*``, builtin...).
        allowlist: Allowlist do agente (``None``/vazia = so HARNESS).

    Returns:
        ``True`` se a ferramenta pode ser vinculada/executada.
    """
    if nome in HARNESS_TOOLS:
        return True
    return bool(allowlist) and nome in set(allowlist)


class ToolBus:
    """Executa ferramentas com allowlist, contexto de sessão e auditoria."""

    def __init__(self, contexto: dict):
        self.contexto = contexto or {}

    # -- construção de tools LangChain -------------------------------------

    def permitidas(self, allowlist: list[str] | None) -> list[ToolEspec]:
        """Ferramentas registradas que passam na allowlist do agente.

        Delega a :func:`ferramenta_permitida` (regra unica T131) —
        a mesma predica aplicada a REST, plugins e ao prompt.
        """
        return [t for t in listar_ferramentas() if ferramenta_permitida(t.nome, allowlist)]

    def tools_langchain(self, allowlist: list[str] | None) -> list[StructuredTool]:
        """Converte as ferramentas permitidas em tools LangChain."""
        return [self._como_tool(spec) for spec in self.permitidas(allowlist)]

    def _como_tool(self, spec: ToolEspec) -> StructuredTool:
        def _exec(**kwargs):
            return self.executar(spec, kwargs)

        return StructuredTool.from_function(
            func=_exec,
            name=spec.nome,
            description=spec.descricao,
            args_schema=spec.esquema,
            metadata={"tool_category": spec.categoria, "tool_risco": spec.risco},
        )

    # -- execução -----------------------------------------------------------

    def executar(self, spec: ToolEspec, kwargs: dict) -> dict:
        """Valida, executa e audita a chamada de uma ferramenta.

        T131: quando o contexto traz ``tool_allowlist``, a allowlist do
        agente e re-checada AQUI (defesa em profundidade no bind do LLM).
        """
        allowlist = self.contexto.get("tool_allowlist")
        if allowlist is not None and not ferramenta_permitida(spec.nome, allowlist):
            self._auditar(spec, kwargs, {"erro": "fora da allowlist"}, "error", 0)
            return {"erro": f"Ferramenta {spec.nome} fora da allowlist do agente."}

        try:
            espec = spec.validar(kwargs)
        except ArgumentosInvalidos as exc:
            self._auditar(spec, kwargs, {"erro": str(exc)}, "error", 0)
            return {"erro": f"Argumentos inválidos para {spec.nome}: {exc}"}

        inicio = time.monotonic()
        try:
            resultado = spec.funcao(**espec.model_dump(), ctx=self.contexto)
            status = "error" if isinstance(resultado, dict) and "erro" in resultado else "done"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha na tool %s: %s", spec.nome, exc)
            resultado = {"erro": str(exc)}
            status = "error"
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        self._auditar(spec, espec.model_dump(), resultado, status, duracao_ms)
        return resultado

    # -- auditoria ----------------------------------------------------------

    def _auditar(
        self, spec: ToolEspec, kwargs: dict, resultado, status: str, duracao_ms: int
    ) -> None:
        session = self.contexto.get("session")
        if session is None:
            return
        from agente_runtime.auditoria.registro import registrar_custo, registrar_evento
        from ferramentas.models import ToolCallLog

        is_harness = spec.nome in HARNESS_TOOLS

        try:
            ToolCallLog.objects.create(
                session=session,
                tool_name=spec.nome,
                tool_category=spec.categoria,
                is_harness_tool=is_harness,
                args=kwargs,
                result_summary=str(resultado)[:500],
                status=status,
                duration_ms=duracao_ms,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao gravar ToolCallLog: %s", exc)

        try:
            tipo = "mcp" if spec.categoria == "mcp" else "tool"
            evento = registrar_evento(
                session=session,
                turn=int(self.contexto.get("turn", 0)),
                tipo=tipo,
                no="toolbus",
                detalhe={
                    "ferramenta": spec.nome,
                    "categoria": spec.categoria,
                    "is_harness": is_harness,
                    "status": status,
                    "args": {k: str(v)[:200] for k, v in (kwargs or {}).items()},
                },
                duracao_ms=duracao_ms,
            )
            registrar_custo(
                tenant_id=self.contexto.get("tenant_id"),
                department_id=self.contexto.get("department_id"),
                session=session,
                momento="execucao",
                recurso=tipo,
                provedor=spec.categoria,
                quantidade=1,
                unidade="chamada",
                custo=0,
                evento=evento,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao auditar chamada de %s: %s", spec.nome, exc)


__all__ = [
    "ToolBus",
    "ToolEspec",
    "HARNESS_TOOLS",
    "RISCO_BAIXO",
    "RISCO_MEDIO",
    "RISCO_ALTO",
    "classificar_risco",
    "registrar_tool",
    "obter_ferramenta",
    "listar_ferramentas",
    "nomes_disponiveis",
    "ferramenta_permitida",
    "FerramentaNaoEncontrada",
    "FerramentaNaoPermitida",
    "ArgumentosInvalidos",
]


def _registrar_builtins() -> None:
    """Garante que as ferramentas built-in estejam registradas na importação."""
    from ferramentas import (
        nativos,  # noqa: F401  (fonte única: 3 tiers + 4 utilitarios de texto)
        tools_a2a,  # noqa: F401  (a2a_delegar — ponte A2A -> runtime)
        tools_builtin,  # noqa: F401
    )


_registrar_builtins()
