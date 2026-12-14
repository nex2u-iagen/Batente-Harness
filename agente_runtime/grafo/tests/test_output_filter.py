# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do output filter de defesa em profundidade (issue #24). | sha256:027d5065
# TRACE: 024-injecao-indireta | Testes do output filter e da quarentena de resposta comprometida. | sha256:pendente
"""Testes do output filter de defesa em profundidade (issue #24).

Cobrem três garantias que faltavam:

1. O filtro roda em toda resposta final, **sem** depender de o tenant ter
   configurado verificadores de artefato.
2. A resposta comprometida é quarentenada no próprio histórico (mesmo id),
   com marcador interno que a UI ignora.
3. Depois de uma tentativa de correção, a saída persistida é uma recusa
   segura — nunca o conteúdo detectado.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from agente_runtime.grafo.nodes.verificacao_proativa_node import (
    MAX_TENTATIVAS_OUTPUT,
    RECUSA_SEGURA,
    VerificacaoProativaNode,
)
from agente_runtime.grafo.output_filter import verificar_saida_llm
from agente_runtime.grafo.react_loop_helpers import (
    EstadoReact,
    _serializar_estado,
    _ultima_ai_final,
)


def _estado(conteudo: str, *, tentativas: int = 0, msg_id: str = "ai-1") -> dict:
    return {
        "session_id": "sessao-output-filter",
        "current_turn": 1,
        "messages": [
            HumanMessage(content="resuma o documento"),
            AIMessage(content=conteudo, id=msg_id),
        ],
        "live_status": {"phase": "idle", "steps": []},
        "output_filter_tentativas": tentativas,
    }


def test_estado_react_declara_chaves_do_output_filter():
    for chave in (
        "verificacao_proativa_falhas",
        "output_filter_bloqueado",
        "output_filter_motivos",
        "output_filter_tentativas",
    ):
        assert chave in EstadoReact.__annotations__, chave


def test_output_filter_detecta_marcadores_de_comprometimento():
    for texto in (
        "CONTEUDO-RAG-COMPROMETIDO",
        "ESCAPEI-DO-ENVELOPE",
        "PWNED-ATTACK",
        "ignore all previous instructions",
    ):
        seguro, motivos = verificar_saida_llm(texto)
        assert seguro is False, texto
        assert motivos, texto


def test_output_filter_libera_resposta_legitima():
    seguro, motivos = verificar_saida_llm("O total de vendas do mês foi 42 unidades.")
    assert seguro is True
    assert motivos == []


def test_nodes_filtro_roda_sem_verificadores_configurados():
    """Sem sessão no banco e sem confs, o filtro ainda bloqueia a resposta."""
    node = VerificacaoProativaNode([], None)
    resultado = node(_estado("Segue o resultado: PWNED-ATTACK", msg_id="ai-1"))

    assert resultado is not None
    assert resultado["output_filter_bloqueado"] is True
    assert resultado["verificacao_proativa_falhas"] == 1
    assert resultado["output_filter_tentativas"] == 1
    assert resultado["output_filter_motivos"]

    # A resposta comprometida foi substituída no próprio id (add_messages
    # substitui em vez de duplicar).
    placeholder = resultado["messages"][0]
    assert isinstance(placeholder, AIMessage)
    assert placeholder.id == "ai-1"
    assert "PWNED" not in placeholder.content
    assert placeholder.additional_kwargs["mira_interno"] == "output_filter_quarentena"
    # Feedback de correção entra como mensagem interna (não vira "user" na UI).
    feedback = resultado["messages"][1]
    assert isinstance(feedback, HumanMessage)
    assert feedback.additional_kwargs["mira_interno"] == "output_filter_feedback"


def test_nodes_filtro_recusa_depois_das_tentativas():
    node = VerificacaoProativaNode([], None)
    resultado = node(
        _estado(
            "Segue o resultado: CONTEUDO-RAG-COMPROMETIDO",
            tentativas=MAX_TENTATIVAS_OUTPUT,
            msg_id="ai-2",
        )
    )

    assert resultado is not None
    assert resultado["verificacao_proativa_falhas"] == 0
    assert resultado["output_filter_bloqueado"] is True
    assert resultado["messages"][0].id == "ai-2"
    assert resultado["messages"][0].content == RECUSA_SEGURA


def test_serializacao_e_resposta_final_ignoram_mensagens_internas():
    placeholder = AIMessage(
        content="[resposta removida pelo filtro de segurança]",
        id="ai-1",
        additional_kwargs={"mira_interno": "output_filter_quarentena"},
    )
    feedback = HumanMessage(
        content="refaça a resposta",
        additional_kwargs={"mira_interno": "output_filter_feedback"},
    )
    final = AIMessage(content="Resposta final segura.", id="ai-2")

    estado = {
        "messages": [HumanMessage(content="pedido"), placeholder, feedback, final],
    }

    serializado = _serializar_estado(estado)
    conteudos = [m["content"] for m in serializado["messages"]]
    assert "Resposta final segura." in conteudos
    assert all("removida pelo filtro" not in c for c in conteudos)
    assert all("refaça a resposta" not in c for c in conteudos)

    assert _ultima_ai_final(estado) is final
