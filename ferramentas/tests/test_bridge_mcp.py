# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do bridge MCP: gate de plano, slug, conexão STDIO real e vínculo. | sha256:3908733f
"""Testes do bridge MCP: gate de plano, slug, conexão STDIO real e vínculo."""

import sys
import textwrap

import pytest

from agente_runtime.models import AgentTemplate
from billing_byok.models import BillingPlan, TenantByokConfig
from ferramentas import bridge_mcp
from ferramentas.bridge_mcp import McpNaoPermitido
from interface_no_code.models import PoliticaIA
from mcp_hub.models import McpServerConnector
from multi_tenant.models import Department, Tenant


def _servidor_mcp_script():
    return textwrap.dedent(
        """
        from mcp.server.fastmcp import FastMCP

        mcp = FastMCP("servidor-teste")

        @mcp.tool()
        def somar(a: int, b: int) -> int:
            return a + b

        @mcp.tool()
        def saudacao(nome: str) -> str:
            return f"Olá, {nome}!"

        mcp.run("stdio")
        """
    )


@pytest.fixture
def tenant_dept(db):
    tenant = Tenant.objects.create(name="MCP Teste", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="Financeiro")
    return tenant, dept


def _plano_com_mcp(tenant, permitido=True):
    plano = BillingPlan.objects.create(
        name="Plano MCP", price_monthly=199.00, allow_external_mcp=permitido
    )
    TenantByokConfig.objects.create(tenant=tenant, plan=plano, max_monthly_budget=500)
    return plano


def _politica_mcp(tenant):
    """Política ativa que autoriza conectores customizados (sem preset)."""
    return PoliticaIA.objects.create(
        tenant=tenant,
        ativo=True,
        versao=1,
        mcp_habilitado=True,
        mcp_conectores_customizados_permitidos=True,
        mcp_categorias_permitidas="outros",
    )


def test_slugifica_nomes():
    assert bridge_mcp.slugificar("Meu Servidor!") == "meu_servidor"
    assert bridge_mcp.slugificar("Analise Fin") == "analise_fin"


def test_gate_permite_sem_config(tenant_dept):
    """Sem TenantByokConfig, o acesso e permitido (default aberto)."""
    tenant, _ = tenant_dept
    # Nao deve lancar excecao
    bridge_mcp.checar_gate_plano(str(tenant.id))


def test_gate_bloqueia_plano_sem_permissao(tenant_dept):
    tenant, _ = tenant_dept
    _plano_com_mcp(tenant, permitido=False)
    with pytest.raises(McpNaoPermitido):
        bridge_mcp.checar_gate_plano(str(tenant.id))


def test_gate_libera_com_permissao(tenant_dept):
    tenant, _ = tenant_dept
    _plano_com_mcp(tenant, permitido=True)
    bridge_mcp.checar_gate_plano(str(tenant.id))  # não deve lançar


def test_lista_e_executa_tools_via_stdio(tenant_dept, tmp_path):
    tenant, dept = tenant_dept
    _plano_com_mcp(tenant, permitido=True)
    _politica_mcp(tenant)
    script = tmp_path / "servidor.py"
    script.write_text(_servidor_mcp_script(), encoding="utf-8")
    conector = McpServerConnector.objects.create(
        tenant=tenant,
        department=dept,
        name="Servidor Teste",
        transport_type="STDIO",
        command=sys.executable,
        args=[str(script)],
        is_active=True,
    )
    ferramentas = bridge_mcp.listar_ferramentas(conector, tenant_id=str(tenant.id))
    nomes = {f["name"] for f in ferramentas}
    assert {"somar", "saudacao"} <= nomes

    resultado = bridge_mcp.executar(
        conector, nome_ferramenta="somar", argumentos={"a": 2, "b": 3}, tenant_id=str(tenant.id)
    )
    assert resultado["resultado"] == "5"


def test_tools_mcp_para_agente_vincula_e_sluga(tenant_dept, tmp_path):
    tenant, dept = tenant_dept
    _plano_com_mcp(tenant, permitido=True)
    _politica_mcp(tenant)
    script = tmp_path / "servidor2.py"
    script.write_text(_servidor_mcp_script(), encoding="utf-8")
    conector = McpServerConnector.objects.create(
        tenant=tenant,
        department=dept,
        name="Servidor Financeiro",
        transport_type="STDIO",
        command=sys.executable,
        args=[str(script)],
        is_active=True,
    )
    agente = AgentTemplate.objects.create(department=dept, name="Agente MCP")
    agente.mcp_servers.add(conector)

    tools = bridge_mcp.tools_mcp_para_agente(agente, tenant_id=str(tenant.id))
    nomes = {t.name for t in tools}
    assert "mcp_servidor_financeiro__somar" in nomes
    assert "mcp_servidor_financeiro__saudacao" in nomes


def test_tools_mcp_bloqueadas_sem_permissao(tenant_dept, tmp_path):
    tenant, dept = tenant_dept
    _plano_com_mcp(tenant, permitido=False)
    _politica_mcp(tenant)
    script = tmp_path / "servidor3.py"
    script.write_text(_servidor_mcp_script(), encoding="utf-8")
    conector = McpServerConnector.objects.create(
        tenant=tenant,
        department=dept,
        name="Servidor Bloqueado",
        transport_type="STDIO",
        command=sys.executable,
        args=[str(script)],
        is_active=True,
    )
    agente = AgentTemplate.objects.create(department=dept, name="Agente MCP")
    agente.mcp_servers.add(conector)
    assert bridge_mcp.tools_mcp_para_agente(agente, tenant_id=str(tenant.id)) == []
