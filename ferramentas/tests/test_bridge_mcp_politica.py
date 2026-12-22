# TRACE: 008-alta-coesao-baixo-acoplamento | TDD: o bridge MCP respeita a Política de IA como mapa de autorização. | sha256:66746f12
# TRACE: politica-ia | TDD: bridge MCP só monta e executa MCP liberado pela política | sha256:pendente
"""TDD: o bridge MCP respeita a Política de IA como mapa de autorização.

Testa as duas pontas do caminho real:

- **Montagem** (`tools_mcp_para_agente`): só entram as tools dos conectores
  vinculados ao agente **e** liberados pela política ativa; a tool sai com
  metadados de origem (preset/categoria) para o guardrail de execução.
- **Execução** (`executar`): relê a política e falha fechado antes de abrir
  a sessão MCP — um vínculo antigo não sobrevive à mudança de política.

Sem política ativa, nada é montado nem executado (fail-closed).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest

from agente_runtime.models import AgentTemplate
from billing_byok.models import BillingPlan, TenantByokConfig
from ferramentas import bridge_mcp
from interface_no_code.models import PoliticaIA
from mcp_hub.models import McpPreset, McpServerConnector
from multi_tenant.models import Department, Tenant


class _FerramentaFalsa:
    """Tool MCP falsa: só o que o bridge lê (name/description/args_schema)."""

    description = ""

    def __init__(self, nome: str) -> None:
        self.name = nome
        self.args_schema = None


@dataclass(frozen=True)
class Cenario:
    tenant: Tenant
    conector: McpServerConnector
    agente: AgentTemplate
    preset_id: str


@pytest.fixture
def cenario(db) -> Cenario:
    tenant = Tenant.objects.create(name="Tenant MCP Política", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="Operações")
    plano = BillingPlan.objects.create(
        name="Plano MCP Política", price_monthly=199.0, allow_external_mcp=True
    )
    TenantByokConfig.objects.create(tenant=tenant, plan=plano, max_monthly_budget=500)

    preset = McpPreset.objects.create(
        nome="GitHub",
        categoria="code",
        descricao="GitHub MCP",
        transport_type="STDIO",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-github"],
    )
    conector = McpServerConnector.objects.create(
        tenant=tenant,
        department=dept,
        name="GitHub",
        transport_type="STDIO",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-github"],
        preset_origin=preset,
        is_active=True,
    )
    agente = AgentTemplate.objects.create(department=dept, name="Agente MCP")
    agente.mcp_servers.add(conector)
    return Cenario(tenant=tenant, conector=conector, agente=agente, preset_id=str(preset.id))


def _politica_ativa(tenant, **campos) -> PoliticaIA:
    base = {"ativo": True, "versao": 1, "mcp_habilitado": True}
    base.update(campos)
    return PoliticaIA.objects.create(tenant=tenant, **base)


@pytest.fixture
def listar_falso(monkeypatch) -> list[str]:
    """Substitui a sessão MCP real por uma lista fixa de tools."""
    chamadas: list[str] = []

    async def _listar(conector):
        chamadas.append(conector.name)
        return [_FerramentaFalsa("somar")]

    monkeypatch.setattr(bridge_mcp, "_listar_async", _listar)
    return chamadas


def _montar(cenario: Cenario) -> list:
    return bridge_mcp.tools_mcp_para_agente(cenario.agente, tenant_id=str(cenario.tenant.id))


# ── Montagem ────────────────────────────────────────────────────────────


def test_mcp_liberado_pela_politica_e_montado_com_metadados(cenario, listar_falso):
    _politica_ativa(
        cenario.tenant,
        mcp_presets_permitidos=cenario.preset_id,
        mcp_categorias_permitidas="code",
    )

    tools = _montar(cenario)

    assert [t.name for t in tools] == ["mcp_github__somar"]
    metadados = tools[0].metadata or {}
    assert metadados["tool_origin"] == "mcp"
    assert metadados["mcp_preset_id"] == cenario.preset_id
    assert metadados["mcp_categoria"] == "code"


def test_mcp_sem_politica_ativa_nao_e_montado(cenario, listar_falso):
    tools = _montar(cenario)

    assert tools == []
    assert listar_falso == [], "não deve nem abrir sessão MCP sem política ativa"


def test_mcp_fora_da_lista_de_presets_nao_e_montado(cenario, listar_falso):
    _politica_ativa(
        cenario.tenant,
        mcp_presets_permitidos=str(uuid.uuid4()),
        mcp_categorias_permitidas="code",
    )

    assert _montar(cenario) == []


def test_mcp_preset_proibido_nao_e_montado(cenario, listar_falso):
    _politica_ativa(
        cenario.tenant,
        mcp_presets_permitidos=cenario.preset_id,
        mcp_presets_proibidos=cenario.preset_id,
        mcp_categorias_permitidas="code",
    )

    assert _montar(cenario) == []


def test_mcp_listas_vazias_nao_montam_fail_closed(cenario, listar_falso):
    _politica_ativa(cenario.tenant)

    assert _montar(cenario) == []
    assert listar_falso == []


def test_mcp_categoria_fora_da_politica_nao_e_montado(cenario, listar_falso):
    _politica_ativa(
        cenario.tenant,
        mcp_presets_permitidos=cenario.preset_id,
        mcp_categorias_permitidas="email",
    )

    assert _montar(cenario) == []


def test_conector_customizado_sem_opt_in_nao_e_montado(cenario, listar_falso):
    from mcp_hub.models import McpServerConnector

    custom = McpServerConnector.objects.create(
        tenant=cenario.tenant,
        department=cenario.conector.department,
        name="Custom",
        transport_type="STDIO",
        command="npx",
        args=["-y", "custom"],
        is_active=True,
    )
    cenario.agente.mcp_servers.add(custom)
    _politica_ativa(
        cenario.tenant,
        mcp_presets_permitidos=cenario.preset_id,
        mcp_categorias_permitidas="code,outros",
    )

    tools = _montar(cenario)

    assert [t.name for t in tools] == ["mcp_github__somar"]


def test_conector_customizado_liberado_com_opt_in_e_categoria_outros(cenario, listar_falso):
    from mcp_hub.models import McpServerConnector

    custom = McpServerConnector.objects.create(
        tenant=cenario.tenant,
        department=cenario.conector.department,
        name="Custom",
        transport_type="STDIO",
        command="npx",
        args=["-y", "custom"],
        is_active=True,
    )
    cenario.agente.mcp_servers.add(custom)
    _politica_ativa(
        cenario.tenant,
        mcp_conectores_customizados_permitidos=True,
        mcp_categorias_permitidas="outros",
    )

    tools = _montar(cenario)

    assert [t.name for t in tools] == ["mcp_custom__somar"]
    assert (tools[0].metadata or {})["mcp_categoria"] == "outros"


# ── Execução (defesa em profundidade) ───────────────────────────────────


def test_execucao_sem_politica_ativa_falha_antes_de_abrir_sessao(cenario, monkeypatch):
    async def _nao_deveria_executar(*args, **kwargs):  # pragma: no cover - guarda
        raise AssertionError("sessão MCP aberta sem autorização da política")

    monkeypatch.setattr(bridge_mcp, "_executar_async", _nao_deveria_executar)

    resultado = bridge_mcp.executar(
        cenario.conector,
        nome_ferramenta="somar",
        argumentos={},
        tenant_id=str(cenario.tenant.id),
    )

    assert "erro" in resultado
    assert "Política de IA" in resultado["erro"]


def test_execucao_com_politica_liberada_chama_o_servidor(cenario, monkeypatch):
    _politica_ativa(
        cenario.tenant,
        mcp_presets_permitidos=cenario.preset_id,
        mcp_categorias_permitidas="code",
    )

    async def _executar(conector, nome_ferramenta, argumentos):
        return f"{conector.name}/{nome_ferramenta}"

    monkeypatch.setattr(bridge_mcp, "_executar_async", _executar)

    resultado = bridge_mcp.executar(
        cenario.conector,
        nome_ferramenta="somar",
        argumentos={"a": 1},
        tenant_id=str(cenario.tenant.id),
    )

    assert resultado == {"resultado": "GitHub/somar"}
