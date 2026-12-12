# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de isolamento multi-tenant no runtime do agente. | sha256:f94139cf
# TRACE: 008-alta-coesao-baixo-acoplamento | Isolamento multi-tenant no runtime do agente (issue #8). | sha256:pendente
"""Testes de isolamento multi-tenant no runtime do agente.

Cobre os pontos pendentes da issue #8:
- AgentTemplate isolado por tenant (via department__tenant)
- Employee isolado por tenant (via department__tenant)
- AgentSession isolado por tenant (via agent_template__department__tenant)
- Política de IA isolada por tenant
"""

from __future__ import annotations

import pytest

from multi_tenant.models import Department, Employee, Tenant

pytestmark = pytest.mark.django_db


def _criar_par_tenants():
    """Cria dois tenants completos com departamentos."""
    tenant_a = Tenant.objects.create(name="Tenant A")
    dep_a = Department.objects.create(tenant=tenant_a, name="TI A")

    tenant_b = Tenant.objects.create(name="Tenant B")
    dep_b = Department.objects.create(tenant=tenant_b, name="TI B")

    return tenant_a, dep_a, tenant_b, dep_b


def test_agent_template_isolado_por_tenant(db):
    """AgentTemplate de tenant A não é retornado em consulta de tenant B."""
    tenant_a, dep_a, tenant_b, dep_b = _criar_par_tenants()

    from agente_runtime.models import AgentTemplate

    tpl_a = AgentTemplate.objects.create(
        department=dep_a,
        name="Template A",
        role="Analista",
        objetivos="Template do tenant A",
    )
    tpl_b = AgentTemplate.objects.create(
        department=dep_b,
        name="Template B",
        role="Analista",
        objetivos="Template do tenant B",
    )

    # Consultar apenas templates do tenant A (via department__tenant)
    templates_a = AgentTemplate.objects.filter(department__tenant=tenant_a)
    assert tpl_a in templates_a
    assert tpl_b not in templates_a

    # Consultar apenas templates do tenant B
    templates_b = AgentTemplate.objects.filter(department__tenant=tenant_b)
    assert tpl_b in templates_b
    assert tpl_a not in templates_b


def test_employee_isolado_por_tenant(db):
    """Employee de tenant A não aparece em consulta de tenant B."""
    tenant_a, dep_a, tenant_b, dep_b = _criar_par_tenants()

    from django.contrib.auth.models import User

    user_a = User.objects.create_user(username="emp_a", password="senha123")
    emp_a = Employee.objects.create(
        user=user_a,
        department=dep_a,
        is_department_admin=True,
    )
    user_b = User.objects.create_user(username="emp_b", password="senha123")
    emp_b = Employee.objects.create(
        user=user_b,
        department=dep_b,
        is_department_admin=True,
    )

    employees_a = Employee.objects.filter(department__tenant=tenant_a)
    assert emp_a in employees_a
    assert emp_b not in employees_a

    employees_b = Employee.objects.filter(department__tenant=tenant_b)
    assert emp_b in employees_b
    assert emp_a not in employees_b


def test_agent_session_isolado_por_tenant(db):
    """AgentSession de tenant A não é acessível por tenant B (sessão manipulada)."""
    tenant_a, dep_a, tenant_b, dep_b = _criar_par_tenants()

    from django.contrib.auth.models import User

    from agente_runtime.models import AgentSession, AgentTemplate

    user_a = User.objects.create_user(username="sess_a", password="senha123")
    emp_a = Employee.objects.create(
        user=user_a,
        department=dep_a,
        is_department_admin=True,
    )

    # Criar AgentTemplate do tenant A
    tpl_a = AgentTemplate.objects.create(
        department=dep_a,
        name="Template A",
        role="Analista",
        objetivos="Template A",
    )

    # Criar sessão do tenant A
    sessao_a = AgentSession.objects.create(
        agent_template=tpl_a,
        employee=emp_a,
        status="RUNNING",
    )

    # Tentar acessar a sessão do tenant A usando filtro de tenant B
    # (simulando sessão manipulada)
    sessoes_tenant_b = AgentSession.objects.filter(agent_template__department__tenant=tenant_b)
    assert sessao_a not in sessoes_tenant_b

    # Consultar sessão por ID com filtro de tenant B → não encontra
    try:
        AgentSession.objects.get(
            id=sessao_a.id,
            agent_template__department__tenant=tenant_b,
        )
        raise AssertionError("Deveria levantar DoesNotExist")
    except AgentSession.DoesNotExist:
        pass  # Esperado: sessão do A não existe para o tenant B


def test_politica_ia_isolada_por_tenant(db):
    """Política de IA de tenant A não afeta tenant B."""
    tenant_a, dep_a, tenant_b, dep_b = _criar_par_tenants()

    from interface_no_code.models import PoliticaIA

    politica_a = PoliticaIA.objects.create(
        tenant=tenant_a,
        versao=1,
        ativo=True,
        micro_vm_obrigatorio=True,
        provedores_permitidos="openai",
    )
    politica_b = PoliticaIA.objects.create(
        tenant=tenant_b,
        versao=1,
        ativo=True,
        micro_vm_obrigatorio=False,
        provedores_permitidos="anthropic",
    )

    # Política do tenant A: micro_vm_obrigatorio=True
    assert politica_a.micro_vm_obrigatorio is True
    assert "openai" in politica_a.provedores_permitidos

    # Política do tenant B: micro_vm_obrigatorio=False
    assert politica_b.micro_vm_obrigatorio is False
    assert "anthropic" in politica_b.provedores_permitidos

    # Consulta isolada: só vê a própria
    politicas_a = PoliticaIA.objects.filter(tenant=tenant_a, ativo=True)
    assert politica_a in politicas_a
    assert politica_b not in politicas_a
