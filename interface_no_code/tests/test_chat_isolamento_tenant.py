# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de isolamento cross-tenant em todas as entradas de chat (issue #12). | sha256:3fd9ded4
# TRACE: 012-isolamento-tenant | Teste de isolamento cross-tenant no chat. | sha256:pendente
"""Testes de isolamento cross-tenant em todas as entradas de chat (issue #12).

Valida que requisicoes autenticadas do tenant A contra sessoes do tenant B
retornam 404/403 em todas as entradas de chat (view, AJAX/API).
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client

from agente_runtime.models import AgentSession, AgentTemplate
from multi_tenant.models import Department, Employee, Tenant


@pytest.fixture
def dois_tenentes(db):
    """Cria dois tenentes com funcionarios e sessoes independentes."""
    # Tenant A
    tenant_a = Tenant.objects.create(name="Tenant A", active_plan_status="ACTIVE")
    dept_a = Department.objects.create(tenant=tenant_a, name="Departamento A")
    user_a = User.objects.create_user(username="user_a", password="senha_a")
    emp_a = Employee.objects.create(user=user_a, department=dept_a)
    agente_a = AgentTemplate.objects.create(
        department=dept_a, name="Agente A", persona_prompt="Assistente A"
    )
    sessao_a = AgentSession.objects.create(
        agent_template=agente_a,
        employee=emp_a,
        status="RUNNING",
    )

    # Tenant B
    tenant_b = Tenant.objects.create(name="Tenant B", active_plan_status="ACTIVE")
    dept_b = Department.objects.create(tenant=tenant_b, name="Departamento B")
    user_b = User.objects.create_user(username="user_b", password="senha_b")
    emp_b = Employee.objects.create(user=user_b, department=dept_b)
    agente_b = AgentTemplate.objects.create(
        department=dept_b, name="Agente B", persona_prompt="Assistente B"
    )
    sessao_b = AgentSession.objects.create(
        agent_template=agente_b,
        employee=emp_b,
        status="RUNNING",
    )

    return {
        "tenant_a": tenant_a,
        "tenant_b": tenant_b,
        "user_a": user_a,
        "user_b": user_b,
        "emp_a": emp_a,
        "emp_b": emp_b,
        "sessao_a": sessao_a,
        "sessao_b": sessao_b,
    }


def test_tenant_a_nao_acessa_sessao_tenant_b_via_view(db, dois_tenentes):
    """Tenant A acessando sessao do tenant B via view chat_agente deve receber 404."""
    client = Client()
    client.force_login(dois_tenentes["user_a"])

    response = client.get(f"/chat/{dois_tenentes['sessao_b'].id}/")
    # View deve bloquear acesso cross-tenant
    assert response.status_code in (403, 404)


def test_tenant_a_nao_acessa_sessao_tenant_b_via_ajax(db, dois_tenentes):
    """Tenant A acessando sessao do tenant B via endpoint AJAX deve receber 404."""
    client = Client()
    client.force_login(dois_tenentes["user_a"])

    response = client.get(
        f"/chat/{dois_tenentes['sessao_b'].id}/ajax/",
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    )
    # AJAX deve bloquear acesso cross-tenant
    assert response.status_code in (403, 404)


def test_tenant_a_acessa_sessao_propria_via_view(db, dois_tenentes):
    """Tenant A acessando sessao propria deve receber 200."""
    client = Client()
    client.force_login(dois_tenentes["user_a"])

    response = client.get(f"/chat/{dois_tenentes['sessao_a'].id}/")
    # Sessao propria deve ser acessível
    assert response.status_code == 200


def test_tenant_a_acessa_sessao_propria_via_ajax(db, dois_tenentes):
    """Tenant A acessando sessao propria via AJAX deve receber 200."""
    client = Client()
    client.force_login(dois_tenentes["user_a"])

    response = client.get(
        f"/chat/{dois_tenentes['sessao_a'].id}/ajax/",
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    )
    assert response.status_code == 200

    import json

    data = json.loads(response.content)
    assert "live_status" in data
    assert "status" in data
