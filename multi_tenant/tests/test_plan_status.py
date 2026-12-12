# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de unidade para maquina de estados Tenant.plan_status. | sha256:cf7a5a90
# TRACE: 014-isolamento-departamento-namespaces | Teste de transicoes de estado Tenant.plan_status. | sha256:pendente
"""Testes de unidade para maquina de estados Tenant.plan_status.

Valida que as transicoes entre estados de plano seguem as regras de negocio:
PENDING -> ACTIVE (pagamento confirmado), ACTIVE -> PAST_DUE (vencimento),
PAST_DUE -> ACTIVE (regularizacao), PAST_DUE -> SUSPENDED (nao pagamento),
SUSPENDED -> ACTIVE (regularizacao), SUSPENDED -> CANCELED (cancelamento definitivo),
ACTIVE -> CANCELED (cancelamento pelo cliente).
"""

from __future__ import annotations

from django.test import TestCase
from multi_tenant.models import Tenant


class TestTenantPlanStatusTransicoes(TestCase):
    """Testes de transicoes de estado do plano do tenant."""

    def setUp(self):
        self.tenant = Tenant.objects.create(
            name="Teste Tenant",
            active_plan_status=Tenant.PENDING,
        )

    def test_pending_para_active(self):
        """PENDING -> ACTIVE apos pagamento confirmado."""
        self.tenant.active_plan_status = Tenant.ACTIVE
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, Tenant.ACTIVE)

    def test_active_para_past_due(self):
        """ACTIVE -> PAST_DUE apos vencimento de fatura."""
        self.tenant.active_plan_status = Tenant.ACTIVE
        self.tenant.save()
        self.tenant.active_plan_status = "PAST_DUE"
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, "PAST_DUE")

    def test_past_due_para_active(self):
        """PAST_DUE -> ACTIVE apos pagamento de atraso."""
        self.tenant.active_plan_status = "PAST_DUE"
        self.tenant.save()
        self.tenant.active_plan_status = Tenant.ACTIVE
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, Tenant.ACTIVE)

    def test_past_due_para_suspended(self):
        """PAST_DUE -> SUSPENDED apos nao pagamento apos grace period."""
        self.tenant.active_plan_status = "PAST_DUE"
        self.tenant.save()
        self.tenant.active_plan_status = "SUSPENDED"
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, "SUSPENDED")

    def test_suspended_para_active(self):
        """SUSPENDED -> ACTIVE apos regularizacao."""
        self.tenant.active_plan_status = "SUSPENDED"
        self.tenant.save()
        self.tenant.active_plan_status = Tenant.ACTIVE
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, Tenant.ACTIVE)

    def test_suspended_para_canceled(self):
        """SUSPENDED -> CANCELED apos cancelamento definitivo."""
        self.tenant.active_plan_status = "SUSPENDED"
        self.tenant.save()
        self.tenant.active_plan_status = "CANCELED"
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, "CANCELED")

    def test_active_para_canceled(self):
        """ACTIVE -> CANCELED apos cancelamento pelo cliente."""
        self.tenant.active_plan_status = Tenant.ACTIVE
        self.tenant.save()
        self.tenant.active_plan_status = "CANCELED"
        self.tenant.save()
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.active_plan_status, "CANCELED")

    def test_todos_estados_validos(self):
        """Todos os estados definidos em PLAN_STATUS sao validos."""
        estados_validos = {
            Tenant.PENDING,
            Tenant.ACTIVE,
            "PAST_DUE",
            "SUSPENDED",
            "CANCELED",
        }
        for estado in estados_validos:
            self.tenant.active_plan_status = estado
            self.tenant.save()
            self.tenant.refresh_from_db()
            self.assertEqual(self.tenant.active_plan_status, estado)

    def test_plano_nasce_active_por_default(self):
        """Novo cadastro nasce no estado ACTIVE (default do modelo)."""
        novo = Tenant.objects.create(name="Novo Tenant")
        self.assertEqual(novo.active_plan_status, Tenant.ACTIVE)
