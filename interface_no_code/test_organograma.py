# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do organograma: presets de departamento, cargo/dono no designer, | sha256:21e5bcb3
"""Testes do organograma: presets de departamento, cargo/dono no designer,
supervisor de departamento e árvore Empresa→Deptos→Agentes.
"""

import pytest
from django.test import Client
from django.urls import reverse

from agente_runtime.models import AgentTemplate
from interface_no_code.presets import PRESETS
from multi_tenant.models import Department

from .test_gestao import criar_empresa, criar_usuario


@pytest.mark.django_db
def test_presets_pagina_lista_presets():
    _, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.get(reverse("interface_no_code:presets"))
    assert resp.status_code == 200
    for preset in PRESETS.values():
        assert preset["nome"] in resp.content.decode("utf-8")


@pytest.mark.django_db
def test_ativar_preset_cria_departamento_e_agentes():
    _, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(reverse("interface_no_code:presets_ativar", args=["rh"]))
    assert resp.status_code == 302
    assert resp.url == reverse("interface_no_code:departamentos")

    novo = Department.objects.get(tenant=dept.tenant, name="Recursos Humanos")
    agentes = AgentTemplate.objects.filter(department=novo)
    assert agentes.count() == len(PRESETS["rh"]["agentes"])
    assert agentes.filter(role="Analista de RH").exists()
    assert agentes.get(name="Analista de Recrutamento").tool_allowlist == [
        "file_skill_office",
        "comm_skill",
    ]
    assert all(a.life_status == "RASCUNHO" for a in agentes)


@pytest.mark.django_db
def test_ativar_preset_duplicado_nao_cria_de_novo():
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    Department.objects.create(tenant=tenant, name="Recursos Humanos")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(reverse("interface_no_code:presets_ativar", args=["rh"]))
    assert resp.status_code == 302
    assert Department.objects.filter(tenant=tenant, name="Recursos Humanos").count() == 1
    assert AgentTemplate.objects.count() == 0


@pytest.mark.django_db
def test_criar_agente_com_cargo_e_dono():
    _, dept = criar_empresa()
    dono_user = criar_usuario("supervisor", dept, username="sup")
    criar_usuario("supervisor", dept, username="sup2")
    dono = dono_user.employee
    client = Client()
    assert client.login(username="sup", password="admin123")

    resp = client.post(
        reverse("interface_no_code:criar_agente"),
        {
            "nome": "Analista Comercial",
            "cargo": "Analista de Vendas",
            "employee_id": str(dono.id),
            "persona_prompt": "Você analisa o funil.",
        },
    )
    assert resp.status_code == 302
    agente = AgentTemplate.objects.get(name="Analista Comercial")
    assert agente.role == "Analista de Vendas"
    assert agente.employee_id == dono.id
    assert agente.life_status == "RASCUNHO"


@pytest.mark.django_db
def test_departamento_form_salva_supervisor_agente():
    _, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    agente = AgentTemplate.objects.create(
        department=dept, name="Supervisor Financeiro", life_status="ATIVO"
    )
    client = Client()
    assert client.login(username="dono", password="admin123")

    novo = Department.objects.create(tenant=dept.tenant, name="Novo Depto")
    resp = client.post(
        reverse("interface_no_code:departamento_editar", args=[novo.id]),
        {"name": "Novo Depto", "description": "", "supervisor_agent": str(agente.id)},
    )
    assert resp.status_code == 302
    novo.refresh_from_db()
    assert novo.supervisor_agent_id == agente.id


@pytest.mark.django_db
def test_departamentos_lista_mostra_supervisor():
    _, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    agente = AgentTemplate.objects.create(
        department=dept, name="Supervisor RH", life_status="ATIVO"
    )
    dept.supervisor_agent = agente
    dept.save()
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.get(reverse("interface_no_code:departamentos"))
    assert resp.status_code == 200
    assert "Supervisor RH" in resp.content.decode("utf-8")


@pytest.mark.django_db
def test_context_processor_organograma_monta_arvore():
    from interface_no_code.context_processors import organograma

    tenant, dept = criar_empresa()
    user = criar_usuario("admin", dept, username="dono")
    AgentTemplate.objects.create(
        department=dept, name="Agente A", role="Cargo A", life_status="PRONTO"
    )

    class FakeRequest:
        def __init__(self):
            self.user = user
            self.is_authenticated = True

    ctx = organograma(FakeRequest())
    arvore = ctx["organograma"]
    # O tenant ganha o departamento "Geral" automático (auto-install de
    # presets MCP); a árvore tem que conter o departamento criado aqui.
    no = next((item for item in arvore if item["nome"] == dept.name), None)
    assert no is not None
    assert no["agentes"][0]["nome"] == "Agente A"
    assert no["agentes"][0]["cargo"] == "Cargo A"
    assert no["supervisor"] is None
