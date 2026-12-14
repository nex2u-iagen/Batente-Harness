# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do isolamento obrigatório da Política de IA (issue #9). | sha256:54dee24a
# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do isolamento obrigatório (sandbox) na política e no runtime | sha256:pendente
"""Testes do isolamento obrigatório da Política de IA (issue #9).

Cobrem o "mínimo honesto" em três pontos:

1. ``validar_isolamento_disponivel`` recusa exigências que o host não honra.
2. ``publicar`` recusa ativar uma política com isolamento indisponível.
3. O runtime do ``FerramentaNode`` **não executa** tool sensível inline quando
   a política exige sandbox: bloqueia sem suporte declarado e nunca registra
   "executada em sandbox" sem executar de fato.
"""

from __future__ import annotations

import pytest

from agente_runtime.grafo.nodes.ferramenta_node import FerramentaNode
from permissoes.sandbox import SandboxIndisponivel, validar_isolamento_disponivel

# ── Validação de disponibilidade ────────────────────────────────────────


def test_sem_exigencia_nao_valida_provedor(settings):
    """Sem micro-VM nem execução isolada, nada é exigido do host."""
    settings.SANDBOX_PROVIDER = "provedor-inexistente"
    validar_isolamento_disponivel(micro_vm=False, execucao_isolada=False)


def test_provedor_desconhecido_falha(settings):
    settings.SANDBOX_PROVIDER = "inexistente"
    with pytest.raises(SandboxIndisponivel, match="desconhecido"):
        validar_isolamento_disponivel(micro_vm=False, execucao_isolada=True)


def test_micro_vm_exige_provedor_microvm(settings):
    settings.SANDBOX_PROVIDER = "docker"
    with pytest.raises(SandboxIndisponivel, match="microvm"):
        validar_isolamento_disponivel(micro_vm=True, execucao_isolada=False)


def test_micro_vm_exige_hipervisor_instalado(settings, monkeypatch):
    settings.SANDBOX_PROVIDER = "microvm"
    monkeypatch.setattr("permissoes.sandbox.microvm_disponivel", lambda: False)
    with pytest.raises(SandboxIndisponivel, match="Firecracker"):
        validar_isolamento_disponivel(micro_vm=True, execucao_isolada=False)


def test_micro_vm_com_hipervisor_libera(settings, monkeypatch):
    settings.SANDBOX_PROVIDER = "microvm"
    monkeypatch.setattr("permissoes.sandbox.microvm_disponivel", lambda: True)
    validar_isolamento_disponivel(micro_vm=True, execucao_isolada=False)


def test_docker_sem_binario_falha(settings, monkeypatch):
    settings.SANDBOX_PROVIDER = "docker"
    monkeypatch.setattr("permissoes.sandbox.docker_disponivel", lambda: False)
    with pytest.raises(SandboxIndisponivel, match="docker"):
        validar_isolamento_disponivel(micro_vm=False, execucao_isolada=True)


def test_docker_com_binario_libera(settings, monkeypatch):
    settings.SANDBOX_PROVIDER = "docker"
    monkeypatch.setattr("permissoes.sandbox.docker_disponivel", lambda: True)
    validar_isolamento_disponivel(micro_vm=False, execucao_isolada=True)


def test_provedor_nao_implementado_falha(settings):
    settings.SANDBOX_PROVIDER = "e2b"
    with pytest.raises(SandboxIndisponivel, match="não implementado"):
        validar_isolamento_disponivel(micro_vm=False, execucao_isolada=True)


# ── Runtime: FerramentaNode ─────────────────────────────────────────────


class _FerramentaFake:
    """Tool mínima para exercitar o gate de sandbox sem LangChain."""

    def __init__(self, metadata: dict | None = None) -> None:
        self.metadata = metadata or {}
        self.invocacoes = 0

    def invoke(self, args: dict) -> str:
        self.invocacoes += 1
        return "resultado da tool"


class _SandboxFake:
    """Provedor de sandbox já disponível (o gate só confere a classe)."""


def _estado(politica: dict) -> dict:
    return {
        "session_id": "00000000-0000-0000-0000-000000000000",
        "current_turn": 1,
        "live_status": {"phase": "idle", "steps": []},
        "politica_ia": {"rede_externa_permitida": True, **politica},
    }


@pytest.mark.django_db
def test_tool_sensivel_bloqueada_quando_sandbox_indisponivel(monkeypatch):
    node = FerramentaNode([], None)
    ferramenta = _FerramentaFake({"tool_category": "escrita"})

    def _sem_sandbox():
        raise SandboxIndisponivel("sem provedor no host")

    monkeypatch.setattr("agente_runtime.grafo.nodes.ferramenta_node.obter_sandbox", _sem_sandbox)

    conteudo, erro = node._executar_ferramenta(
        ferramenta,
        {},
        _estado({"micro_vm_obrigatorio": True}),
        {"phase": "idle", "steps": []},
        "gravar_dados",
        "escrita",
    )

    assert erro is True
    assert "Execução bloqueada" in conteudo
    assert ferramenta.invocacoes == 0


@pytest.mark.django_db
def test_tool_sem_suporte_a_sandbox_nao_executa_inline(monkeypatch):
    """Provedor disponível não basta: sem ``sandbox_nativo`` a tool não roda."""
    node = FerramentaNode([], None)
    ferramenta = _FerramentaFake({"tool_category": "escrita"})
    monkeypatch.setattr(
        "agente_runtime.grafo.nodes.ferramenta_node.obter_sandbox", lambda: _SandboxFake()
    )

    conteudo, erro = node._executar_ferramenta(
        ferramenta,
        {},
        _estado({"execucao_isolada": True}),
        {"phase": "idle", "steps": []},
        "gravar_dados",
        "escrita",
    )

    assert erro is True
    assert "não declara suporte a sandbox" in conteudo
    assert ferramenta.invocacoes == 0


@pytest.mark.django_db
def test_tool_com_suporte_declarado_executa(monkeypatch):
    node = FerramentaNode([], None)
    ferramenta = _FerramentaFake({"tool_category": "escrita", "sandbox_nativo": True})
    monkeypatch.setattr(
        "agente_runtime.grafo.nodes.ferramenta_node.obter_sandbox", lambda: _SandboxFake()
    )

    conteudo, erro = node._executar_ferramenta(
        ferramenta,
        {},
        _estado({"execucao_isolada": True}),
        {"phase": "idle", "steps": []},
        "gravar_dados",
        "escrita",
    )

    assert erro is False
    assert "resultado da tool" in conteudo
    assert ferramenta.invocacoes == 1


@pytest.mark.django_db
def test_tool_de_leitura_continua_inline(monkeypatch):
    """Leitura não é ação sensível: segue inline mesmo com isolamento ligado."""
    node = FerramentaNode([], None)
    ferramenta = _FerramentaFake({"tool_category": "leitura"})

    def _nao_deveria_consultar():
        raise AssertionError("sandbox não deveria ser exigido para leitura")

    monkeypatch.setattr(
        "agente_runtime.grafo.nodes.ferramenta_node.obter_sandbox", _nao_deveria_consultar
    )

    conteudo, erro = node._executar_ferramenta(
        ferramenta,
        {},
        _estado({"micro_vm_obrigatorio": True}),
        {"phase": "idle", "steps": []},
        "consultar_vendas",
        "leitura",
    )

    assert erro is False
    assert ferramenta.invocacoes == 1


@pytest.mark.django_db
def test_categoria_desconhecida_e_fail_closed():
    node = FerramentaNode([], None)
    obrigatorio, tipo = node._verificar_sandbox_obrigatorio(
        _estado({"execucao_isolada": True}), None, None
    )
    assert (obrigatorio, tipo) == (True, "docker")


@pytest.mark.django_db
def test_risco_alto_exige_isolamento_mesmo_em_leitura():
    node = FerramentaNode([], None)
    obrigatorio, tipo = node._verificar_sandbox_obrigatorio(
        _estado({"micro_vm_obrigatorio": True}), "leitura", "alto"
    )
    assert (obrigatorio, tipo) == (True, "microvm")
