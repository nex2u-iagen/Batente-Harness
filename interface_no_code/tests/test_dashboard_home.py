"""Regressão do dashboard (issue #23): 200 com e sem provedores configurados.

O bug: import local de CustoRecurso dentro de `if not provedores_ativos`
tornava a variável local de toda a função; com TenantModelConfig ativo o
`if` não rodava e a linha de custo mensal estourava UnboundLocalError → 500.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from agente_runtime.models import AgentTemplate
from billing_byok.models import TenantModelConfig
from multi_tenant.models import Department, Employee, GovernanceLevel, Tenant


@pytest.mark.django_db
@pytest.mark.parametrize("com_provedores", [True, False])
def test_dashboard_200_com_e_sem_provedores(com_provedores):
    tenant = Tenant.objects.create(name="Empresa Dash", active_plan_status="ACTIVE")
    dep = Department.objects.create(tenant=tenant, name="Ops")
    nivel = GovernanceLevel.objects.create(tenant=tenant, name="Operador")
    user = User.objects.create_user(username="dash_user", password="senha123")
    Employee.objects.create(user=user, department=dep, governance_level=nivel)

    AgentTemplate.objects.create(department=dep, name="Agente Dash", life_status="ATIVO")

    if com_provedores:
        TenantModelConfig.objects.create(
            tenant=tenant, provider="openai", model_name="gpt-4o-mini", is_active=True
        )

    client = Client()
    assert client.login(username="dash_user", password="senha123")

    resp = client.get(reverse("interface_no_code:home"))
    assert resp.status_code == 200, "dashboard 500 (issue #23) regressou"
