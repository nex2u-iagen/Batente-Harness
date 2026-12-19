# TRACE: 008-alta-coesao-baixo-acoplamento | Trilha auditavel de movimentacao de dinheiro feita por agentes. | sha256:217d445e
"""Trilha auditavel de movimentacao de dinheiro feita por agentes.

Toda chamada de ferramenta que movimenta dinheiro (ex.: PIX/pagamento no MCP
Nubank) e classificada aqui, vira uma ``TransacaoFinanceira`` (auditoria) e
exige decisao humana explicita antes da execucao. O mesmo fato gera
``AgentTraceEvent`` para a observabilidade e logs sem dados sensiveis.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from django.utils import timezone

logger = logging.getLogger(__name__)

_TOKENS_MOVIMENTO: dict[str, str] = {
    "pix": "pix",
    "pagamento": "pagamento",
    "pagamentos": "pagamento",
    "payment": "pagamento",
    "payments": "pagamento",
    "pay": "pagamento",
    "pagar": "pagamento",
    "transfer": "transferencia",
    "transferencia": "transferencia",
    "transferir": "transferencia",
    "ted": "transferencia",
    "doc": "transferencia",
    "remessa": "transferencia",
    "send_money": "transferencia",
    "enviar_dinheiro": "transferencia",
    "boleto": "boleto",
    "boletos": "boleto",
    "saque": "saque",
    "sacar": "saque",
    "withdraw": "saque",
    "refund": "reembolso",
    "reembolso": "reembolso",
    "reembolsar": "reembolso",
    "charge": "cobranca",
    "cobranca": "cobranca",
    "checkout": "cobranca",
    "billing": "cobranca",
    "fatura": "cobranca",
    "debit": "debito",
    "debito": "debito",
}
_TOKENS_LEITURA = frozenset(
    {
        "get",
        "list",
        "listar",
        "consultar",
        "consult",
        "query",
        "buscar",
        "search",
        "status",
        "saldo",
        "balance",
        "extrato",
        "statement",
        "historico",
        "history",
        "detail",
        "detalhe",
        "info",
        "read",
        "ler",
        "validar",
        "validate",
        "simular",
        "simulate",
        "preview",
        "visualizar",
        "obter",
        "fetch",
    }
)
_TOKENS_ACAO = frozenset(
    {
        "create",
        "criar",
        "enviar",
        "send",
        "transfer",
        "transferir",
        "pagar",
        "pay",
        "realizar",
        "executar",
        "fazer",
        "agendar",
        "schedule",
        "cancel",
        "cancelar",
        "refund",
        "reembolsar",
        "withdraw",
        "sacar",
        "emitir",
        "gerar",
        "nova",
        "novo",
    }
)

_ALIASES_VALOR = (
    "valor",
    "value",
    "amount",
    "quantia",
    "total",
    "valor_transferencia",
)
_ALIASES_VALOR_CENTAVOS = ("valor_centavos", "amount_cents", "value_cents")
_ALIASES_MOEDA = ("moeda", "currency", "coin")
_ALIASES_DESTINATARIO = (
    "destinatario",
    "destinatario_nome",
    "nome_destinatario",
    "recipient",
    "recipient_name",
    "beneficiary",
    "beneficiary_name",
    "favorecido",
    "nome_favorecido",
    "receiver",
    "to",
    "nome",
    "name",
    "full_name",
)
_ALIASES_DOCUMENTO = (
    "documento",
    "destinatario_documento",
    "cpf",
    "cnpj",
    "cpf_cnpj",
    "tax_id",
    "document",
)
_ALIASES_CHAVE = (
    "chave",
    "chave_pix",
    "pix_key",
    "key",
    "account",
    "account_id",
    "account_number",
    "conta",
    "destinatario_chave",
    "iban",
    "agencia_conta",
    "endereco",
    "address",
    "branch",
    "routing_number",
)
_ALIASES_DESCRICAO = (
    "descricao",
    "description",
    "mensagem",
    "message",
    "memo",
    "observacao",
    "motivo",
)


@dataclass(frozen=True)
class ResumoFinanceiro:
    """Dados humanos da operacao financeira exibidos para validacao."""

    operacao: str
    valor: Decimal | None = None
    moeda: str = "BRL"
    destinatario_nome: str = ""
    destinatario_documento: str = ""
    destinatario_chave: str = ""
    descricao: str = ""
    campos_ausentes: tuple[str, ...] = field(default_factory=tuple)

    def para_dict(self) -> dict[str, Any]:
        """Serializa para JSON (payload do pedido de aprovacao)."""
        return {
            "operacao": self.operacao,
            "valor": str(self.valor) if self.valor is not None else "",
            "moeda": self.moeda,
            "destinatario_nome": self.destinatario_nome,
            "destinatario_documento": self.destinatario_documento,
            "destinatario_chave": self.destinatario_chave,
            "descricao": self.descricao,
            "campos_ausentes": list(self.campos_ausentes),
        }

    @classmethod
    def de_dict(cls, dados: dict | None) -> ResumoFinanceiro | None:
        """Reconstroi o resumo salvo no payload do pedido de execucao."""
        if not isinstance(dados, dict) or not dados:
            return None
        valor_texto = str(dados.get("valor") or "").strip()
        valor = None
        if valor_texto:
            try:
                valor = Decimal(valor_texto)
            except InvalidOperation:
                valor = None
        return cls(
            operacao=str(dados.get("operacao") or "movimentacao_financeira"),
            valor=valor,
            moeda=str(dados.get("moeda") or "BRL"),
            destinatario_nome=str(dados.get("destinatario_nome") or ""),
            destinatario_documento=str(dados.get("destinatario_documento") or ""),
            destinatario_chave=str(dados.get("destinatario_chave") or ""),
            descricao=str(dados.get("descricao") or ""),
            campos_ausentes=tuple(str(c) for c in (dados.get("campos_ausentes") or [])),
        )


def _tokens(nome: str) -> list[str]:
    """Separa o nome da ferramenta em tokens normalizados (sem prefixo mcp_)."""
    base = nome.lower()
    if "__" in base:
        base = base.split("__", 1)[1]
    elif base.startswith("mcp_"):
        base = base[4:]
    return [tok for tok in re.split(r"[^a-z0-9]+", base) if tok]


def _conector_financeiro(connector) -> bool:
    """True quando o conector pertence a categoria financeira ou e OAuth oficial."""
    if connector is None:
        return False
    preset = getattr(connector, "preset_origin", None)
    if preset is None:
        return False
    return str(getattr(preset, "categoria", "") or "").lower() == "financeiro"


def _achatar_args(args: dict, nivel: int = 0) -> dict:
    """Achata dicts aninhados (ex.: payload/data) para facilitar a extracao."""
    if not isinstance(args, dict) or nivel > 2:
        return args if isinstance(args, dict) else {}
    plano: dict = {}
    for chave, valor in args.items():
        if isinstance(valor, dict):
            for sub_chave, sub_valor in _achatar_args(valor, nivel + 1).items():
                plano.setdefault(sub_chave, sub_valor)
            plano.setdefault(chave, valor)
        else:
            plano.setdefault(chave, valor)
    return plano


def _normalizar_chave(chave: object) -> str:
    """Normaliza chave de argumento (minuscula e espacos para underscore)."""
    return str(chave).strip().lower().replace(" ", "_")


def _buscar(args: dict, aliases: tuple[str, ...]) -> tuple[str, Any]:
    """Retorna ``(valor, chave_original)`` do primeiro alias escalar com conteudo.

    Estruturas aninhadas (ex.: ``destinatario: {nome, chave}``) são ignoradas
    aqui porque ``_achatar_args`` já expôs as chaves internas; devolver o dict
    inteiro como nome do destinatário produziria um valor inútil para a
    conferência humana.
    """
    normalizado = {_normalizar_chave(k): (k, v) for k, v in args.items()}
    for alias in aliases:
        if alias in normalizado:
            original, valor = normalizado[alias]
            if isinstance(valor, (dict, list, tuple)):
                continue
            if valor not in (None, ""):
                return str(original), valor
    return "", None


def _parse_valor(valor: object) -> Decimal | None:
    """Converte valores em formatos BR/EN para Decimal com duas casas."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        try:
            return Decimal(str(valor)).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None
    texto = str(valor).strip()
    if not texto:
        return None
    texto = re.sub(r"[^\d,.\-]", "", texto)
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def detectar_operacao_financeira(
    nome_tool: str, args: dict | None = None, connector=None
) -> ResumoFinanceiro | None:
    """Classifica a chamada como movimentacao de dinheiro, ou ``None``.

    Regras:
    - nome com tokens de leitura (get/list/saldo/extrato...) sem token de acao
      e consulta: nao exige aprovacao financeira;
    - nome com token de movimentacao (pix, pagamento, transferencia, boleto,
      saque, reembolso, cobranca, debito) e movimentacao;
    - qualquer outra ferramenta de um conector da categoria ``financeiro``
      (ex.: Nubank) e tratada como movimentacao (fail-closed).
    """
    if not nome_tool:
        return None
    tokens = _tokens(nome_tool)
    conjunto = set(tokens)

    if conjunto & _TOKENS_LEITURA and not (conjunto & _TOKENS_ACAO):
        return None

    operacao = ""
    for token in tokens:
        if token in _TOKENS_MOVIMENTO:
            operacao = _TOKENS_MOVIMENTO[token]
            break
    if not operacao:
        if not _conector_financeiro(connector):
            return None
        operacao = "movimentacao_financeira"

    plano = _achatar_args(args or {})
    chave_valor, bruto_valor = _buscar(plano, _ALIASES_VALOR)
    valor = _parse_valor(bruto_valor)
    if valor is None and not chave_valor:
        _chave_cent, bruto_cent = _buscar(plano, _ALIASES_VALOR_CENTAVOS)
        if bruto_cent is not None:
            centavos = _parse_valor(bruto_cent)
            if centavos is not None:
                valor = (centavos / Decimal("100")).quantize(Decimal("0.01"))

    _chave_moeda, bruto_moeda = _buscar(plano, _ALIASES_MOEDA)
    moeda = str(bruto_moeda or "BRL").strip().upper()[:10] or "BRL"
    _chave_dest, bruto_dest = _buscar(plano, _ALIASES_DESTINATARIO)
    _chave_doc, bruto_doc = _buscar(plano, _ALIASES_DOCUMENTO)
    _chave_pix, bruto_pix = _buscar(plano, _ALIASES_CHAVE)
    _chave_desc, bruto_desc = _buscar(plano, _ALIASES_DESCRICAO)

    # "transferência" é ambígua fora de um conector financeiro: o handoff
    # entre agentes também se chama assim. Sem valor nem identificação de
    # quem recebe, trata-se de transferência de tarefa/arquivo, não de
    # dinheiro. Dentro de conector financeiro a classificação continua
    # fail-closed.
    if (
        connector is None
        and operacao == "transferencia"
        and valor is None
        and not any(str(v or "").strip() for v in (bruto_dest, bruto_doc, bruto_pix))
    ):
        return None

    from observabilidade.compliance import sanitizar_dados

    destinatario_nome = str(bruto_dest or "").strip()[:200]
    destinatario_documento = str(sanitizar_dados(str(bruto_doc or "").strip()))[:40]
    destinatario_chave = str(sanitizar_dados(str(bruto_pix or "").strip()))[:255]
    descricao = str(bruto_desc or "").strip()

    ausentes: list[str] = []
    if valor is None:
        ausentes.append("valor")
    if not destinatario_nome and not destinatario_chave and not destinatario_documento:
        ausentes.append("destinatario")

    return ResumoFinanceiro(
        operacao=operacao,
        valor=valor,
        moeda=moeda,
        destinatario_nome=destinatario_nome,
        destinatario_documento=destinatario_documento,
        destinatario_chave=destinatario_chave,
        descricao=descricao,
        campos_ausentes=tuple(ausentes),
    )


def resolver_connector(session, nome_tool: str):
    """Resolve o conector MCP do departamento da sessao a partir do nome da tool."""
    if session is None or not str(nome_tool).startswith("mcp_"):
        return None
    if "__" not in nome_tool:
        return None
    prefixo = nome_tool.split("__", 1)[0][4:]
    try:
        from ferramentas.bridge_mcp import slugificar
        from mcp_hub.models import McpServerConnector

        agente = getattr(session, "agent_template", None)
        depto = getattr(agente, "department", None)
        if depto is None:
            emp = getattr(session, "employee", None)
            depto = getattr(emp, "department", None)
        if depto is None:
            return None
        conectores = McpServerConnector.objects.filter(
            department=depto, is_active=True
        ).select_related("preset_origin")
        for conector in conectores:
            if slugificar(conector.name) == prefixo:
                return conector
    except Exception as exc:  # noqa: BLE001 - resolucao best-effort para auditoria
        logger.debug("Falha ao resolver conector para %s: %s", nome_tool, exc)
    return None


def _contexto_sessao(session):
    """Extrai (tenant_id, department_id, turn) da sessao do agente."""
    if session is None:
        return None, None, 0
    depto = getattr(getattr(session, "agent_template", None), "department", None)
    if depto is None:
        depto = getattr(getattr(session, "employee", None), "department", None)
    if depto is None:
        return None, None, 0
    turn = int(getattr(session, "current_turn", 0) or 0)
    return depto.tenant_id, depto.id, turn


def _registrar_trace(session, tipo: str, evento: str, detalhe: dict) -> None:
    """Grava evento de rastreio na sessao (observabilidade/auditoria)."""
    if session is None:
        logger.info(
            "Transacao financeira | evento=%s | detalhe=%s",
            evento,
            {k: v for k, v in detalhe.items() if k not in {"payload_proposto"}},
        )
        return
    try:
        from agente_runtime.auditoria.registro import registrar_evento

        turn = int(getattr(session, "current_turn", 0) or 0)
        registrar_evento(
            session=session,
            turn=turn,
            tipo=tipo,
            no="financeiro",
            detalhe={"evento": evento, **detalhe},
        )
    except Exception as exc:  # noqa: BLE001 - auditoria nao derruba o fluxo
        logger.warning("Falha ao registrar trace financeiro (%s): %s", evento, exc)


def validar_payload_financeiro(payload: dict | None) -> tuple[bool, str]:
    """Valida se o resumo financeiro do pedido tem valor e destinatario.

    Fail-closed: sem valor valido (> 0) ou sem nenhuma identificacao de quem
    recebe (nome, documento ou chave/conta) a aprovacao humana nao pode
    liberar a movimentacao.
    """
    if not isinstance(payload, dict):
        return True, ""
    dados = payload.get("financeiro")
    if dados is None:
        return True, ""
    if not isinstance(dados, dict):
        return False, "Dados financeiros do pedido estao invalidos."

    valor_texto = str(dados.get("valor") or "").strip()
    try:
        valor = Decimal(valor_texto)
    except (InvalidOperation, ValueError):
        valor = None
    if valor is None or valor <= 0:
        return False, "Valor da movimentacao financeira ausente ou invalido."

    destinatario = any(
        str(dados.get(campo) or "").strip()
        for campo in ("destinatario_nome", "destinatario_documento", "destinatario_chave")
    )
    if not destinatario:
        return False, "Destinatario da movimentacao financeira nao identificado."
    return True, ""


def registrar_proposta(
    *,
    session,
    execution_request_id: str,
    nome_tool: str,
    args: dict | None = None,
    connector=None,
    resumo: ResumoFinanceiro | None = None,
):
    """Registra a transacao financeira proposta (aguardando aprovacao humana).

    Idempotente por ``execution_request``: o resume do gate reaproveita o
    mesmo pedido e nao duplica a transacao.
    """
    from auditoria.models import TransacaoFinanceira
    from observabilidade.compliance import sanitizar_dados

    if (
        execution_request_id
        and TransacaoFinanceira.objects.filter(execution_request_id=execution_request_id).exists()
    ):
        return TransacaoFinanceira.objects.filter(execution_request_id=execution_request_id).first()
    if session is None:
        return None
    resumo = resumo or detectar_operacao_financeira(nome_tool, args or {}, connector)
    if resumo is None:
        return None
    tenant_id, department_id, _turn = _contexto_sessao(session)
    if not tenant_id or not department_id:
        logger.warning("Transacao financeira sem tenant/departamento para %s", nome_tool)
        return None
    preset = getattr(connector, "preset_origin", None) if connector is not None else None
    transacao = TransacaoFinanceira.objects.create(
        tenant_id=tenant_id,
        department_id=department_id,
        session=session,
        execution_request_id=execution_request_id or None,
        connector=connector,
        preset=preset,
        ferramenta=nome_tool[:200],
        operacao=resumo.operacao[:60],
        valor=resumo.valor,
        moeda=resumo.moeda,
        destinatario_nome=resumo.destinatario_nome,
        destinatario_documento=resumo.destinatario_documento,
        destinatario_chave=resumo.destinatario_chave,
        descricao=resumo.descricao,
        payload_proposto=sanitizar_dados(args or {}),
        status="aguardando_aprovacao",
    )
    _registrar_trace(
        session,
        "aprovacao",
        "transacao_proposta",
        {
            "transacao_id": str(transacao.id),
            "ferramenta": nome_tool,
            "operacao": resumo.operacao,
            "valor": str(resumo.valor) if resumo.valor is not None else "",
            "moeda": resumo.moeda,
            "destinatario": resumo.destinatario_nome or resumo.destinatario_chave,
        },
    )
    logger.info(
        "Transacao financeira proposta | id=%s | sessao=%s | ferramenta=%s | operacao=%s",
        str(transacao.id)[:8],
        str(getattr(session, "id", ""))[:8],
        nome_tool,
        resumo.operacao,
    )
    return transacao


def _usuario_aprovador(aprovador):
    """Aceita User ou Employee e devolve o User para a FK do aprovador."""
    if aprovador is None:
        return None
    if hasattr(aprovador, "is_authenticated"):
        return aprovador
    return getattr(aprovador, "user", None)


def registrar_decisao(
    *,
    execution_request,
    aprovado: bool,
    aprovador=None,
    motivo: str = "",
):
    """Atualiza a transacao financeira com a decisao humana registrada no broker."""
    from auditoria.models import TransacaoFinanceira

    if execution_request is None:
        return None
    transacao = TransacaoFinanceira.objects.filter(
        execution_request_id=execution_request.id
    ).first()
    if transacao is None:
        return None
    if transacao.status in {"executada", "falha"}:
        return transacao

    # Reflete na trilha o payload efetivamente aprovado (pode ter sido
    # ajustado pelo humano no Inbox antes da decisão).
    payload = execution_request.payload if isinstance(execution_request.payload, dict) else {}
    resumo_aprovado = ResumoFinanceiro.de_dict(payload.get("financeiro"))
    campos_atualizados = ["status", "aprovador", "aprovado_em", "motivo_decisao", "updated_at"]
    if resumo_aprovado is not None:
        transacao.operacao = resumo_aprovado.operacao[:60]
        transacao.valor = resumo_aprovado.valor
        transacao.moeda = resumo_aprovado.moeda
        transacao.destinatario_nome = resumo_aprovado.destinatario_nome
        transacao.destinatario_documento = resumo_aprovado.destinatario_documento
        transacao.destinatario_chave = resumo_aprovado.destinatario_chave
        transacao.descricao = resumo_aprovado.descricao
        campos_atualizados.extend(
            [
                "operacao",
                "valor",
                "moeda",
                "destinatario_nome",
                "destinatario_documento",
                "destinatario_chave",
                "descricao",
            ]
        )

    transacao.status = "aprovada" if aprovado else "rejeitada"
    transacao.aprovador = _usuario_aprovador(aprovador)
    transacao.aprovado_em = timezone.now()
    transacao.motivo_decisao = str(motivo or "")[:2000]
    transacao.save(update_fields=campos_atualizados)
    session = transacao.session or getattr(execution_request, "session", None)
    _registrar_trace(
        session,
        "aprovacao",
        "transacao_decidida",
        {
            "transacao_id": str(transacao.id),
            "status": transacao.status,
            "aprovador_id": str(transacao.aprovador_id or ""),
            "motivo": transacao.motivo_decisao[:300],
        },
    )
    logger.info(
        "Transacao financeira decidida | id=%s | status=%s | aprovador=%s",
        str(transacao.id)[:8],
        transacao.status,
        str(transacao.aprovador_id or ""),
    )
    return transacao


def registrar_resultado(
    *,
    session_id: str | None,
    nome_tool: str,
    sucesso: bool,
    resumo_resultado: str = "",
):
    """Marca a transacao aprovada como executada/falha apos a chamada real."""
    from auditoria.models import TransacaoFinanceira
    from observabilidade.compliance import sanitizar_dados

    if not session_id:
        return None
    # Só uma transação efetivamente aprovada pelo humano pode virar
    # executada/falha; pedido ainda aguardando decisão nunca é "resultado".
    transacao = (
        TransacaoFinanceira.objects.filter(
            session_id=session_id,
            ferramenta=nome_tool,
            status="aprovada",
        )
        .order_by("-created_at")
        .first()
    )
    if transacao is None:
        return None
    transacao.status = "executada" if sucesso else "falha"
    transacao.resultado_resumo = str(sanitizar_dados(str(resumo_resultado or "")))[:2000]
    transacao.save(update_fields=["status", "resultado_resumo", "updated_at"])
    session = transacao.session
    _registrar_trace(
        session,
        "mcp" if nome_tool.startswith("mcp_") else "tool",
        "transacao_resultado",
        {
            "transacao_id": str(transacao.id),
            "ferramenta": nome_tool,
            "status": transacao.status,
        },
    )
    logger.info(
        "Transacao financeira concluida | id=%s | status=%s | ferramenta=%s",
        str(transacao.id)[:8],
        transacao.status,
        nome_tool,
    )
    return transacao


def marcar_rejeitada_por_bloqueio(*, execution_request_id: str | None, motivo: str = "") -> None:
    """Fecha a transacao como rejeitada quando o broker/politica bloqueia."""
    from auditoria.models import TransacaoFinanceira

    if not execution_request_id:
        return
    transacao = TransacaoFinanceira.objects.filter(
        execution_request_id=execution_request_id, status="aguardando_aprovacao"
    ).first()
    if transacao is None:
        return
    transacao.status = "rejeitada"
    transacao.motivo_decisao = str(motivo or "Bloqueada pela politica.")[:2000]
    transacao.save(update_fields=["status", "motivo_decisao", "updated_at"])


__all__ = [
    "ResumoFinanceiro",
    "detectar_operacao_financeira",
    "marcar_rejeitada_por_bloqueio",
    "registrar_decisao",
    "registrar_proposta",
    "registrar_resultado",
    "resolver_connector",
    "validar_payload_financeiro",
]
