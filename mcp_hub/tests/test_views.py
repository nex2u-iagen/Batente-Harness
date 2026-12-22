# TRACE: 008-alta-coesao-baixo-acoplamento | Testes das views MCP Hub. | sha256:9378f255
"""Testes das views MCP Hub."""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from mcp_hub.models import McpPreset, McpServerConnector
from multi_tenant.models import Department, Employee, Tenant


@pytest.fixture
def tenant(db):
    return Tenant.objects.create(name="Empresa Teste")


@pytest.fixture
def department(tenant):
    return Department.objects.create(name="TI", tenant=tenant)


@pytest.fixture
def user_with_dept(department):
    u = User.objects.create_user(username="admin_mcp", password="test123", is_staff=True)
    Employee.objects.create(user=u, department=department, is_department_admin=True)
    return u


@pytest.fixture
def client_logado(user_with_dept):
    c = Client()
    c.force_login(user_with_dept)
    return c


@pytest.fixture
def preset(db):
    return McpPreset.objects.create(
        nome="Brave Search",
        descricao="Busca web",
        categoria="busca",
        icon="\U0001f981",
        transport_type="SSE",
        endpoint_url="https://mcp.brave.com/sse",
        requires_api_key=True,
        api_key_env_var="BRAVE_API_KEY",
    )


@pytest.fixture
def preset_stdio(db):
    return McpPreset.objects.create(
        nome="Preset STDIO Teste",
        descricao="Preset aprovado STDIO para testes",
        categoria="code",
        icon="\U0001f4e6",
        transport_type="STDIO",
        command="npx",
        args=["-y", "servidor-teste"],
    )


@pytest.fixture
def connector(tenant, department):
    return McpServerConnector.objects.create(
        tenant=tenant,
        department=department,
        name="Slack Corp",
        transport_type="STDIO",
        command="npx",
        is_active=True,
    )


class TestMcpLista:
    def test_ok(self, client_logado):
        resp = client_logado.get(reverse("mcp_hub:mcp_lista"))
        assert resp.status_code == 200

    def test_busca(self, client_logado, connector):
        resp = client_logado.get(reverse("mcp_hub:mcp_lista") + "?q=Slack")
        assert resp.status_code == 200

    def test_vazio(self, client_logado):
        resp = client_logado.get(reverse("mcp_hub:mcp_lista"))
        assert resp.status_code == 200


class TestMcpForm:
    def test_novo(self, client_logado):
        resp = client_logado.get(reverse("mcp_hub:mcp_novo"))
        assert resp.status_code == 200

    def test_editar(self, client_logado, connector):
        resp = client_logado.get(reverse("mcp_hub:mcp_editar", args=[connector.id]))
        assert resp.status_code == 200

    def test_post_cria(self, client_logado, department, preset_stdio):
        resp = client_logado.post(
            reverse("mcp_hub:mcp_novo"),
            {
                "name": "Novo MCP",
                "transport_type": "STDIO",
                "preset_stdio": str(preset_stdio.id),
                "is_active": True,
            },
        )
        assert resp.status_code == 302
        criado = McpServerConnector.objects.get(name="Novo MCP")
        assert criado.command == "npx"
        assert criado.args == ["-y", "servidor-teste"]
        assert criado.preset_origin == preset_stdio

    def test_post_cria_comando_livre_e_recusado(self, client_logado, department):
        """STDIO preset-only: POST com comando livre não cria conector (item 18)."""
        resp = client_logado.post(
            reverse("mcp_hub:mcp_novo"),
            {
                "name": "MCP Malicioso",
                "transport_type": "STDIO",
                "command": "curl",
                "args": "[]",
                "is_active": True,
            },
        )
        assert resp.status_code == 200  # re-renderiza com erro
        assert not McpServerConnector.objects.filter(name="MCP Malicioso").exists()

    def test_post_edita(self, client_logado, connector, preset_stdio):
        resp = client_logado.post(
            reverse("mcp_hub:mcp_editar", args=[connector.id]),
            {
                "name": "Slack Atualizado",
                "transport_type": "STDIO",
                "preset_stdio": str(preset_stdio.id),
                "is_active": True,
            },
        )
        assert resp.status_code == 302
        connector.refresh_from_db()
        assert connector.name == "Slack Atualizado"
        assert connector.preset_origin == preset_stdio


class TestMcpInstalarPreset:
    def test_instalar(self, client_logado, preset, department):
        resp = client_logado.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset.id]))
        assert resp.status_code == 302
        assert McpServerConnector.objects.filter(
            department=department, name="Brave Search"
        ).exists()

    def test_duplicado(self, client_logado, preset, department, tenant):
        McpServerConnector.objects.create(
            tenant=tenant,
            department=department,
            name="Brave Search",
            transport_type="SSE",
            endpoint_url="https://mcp.brave.com/sse",
        )
        resp = client_logado.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset.id]))
        assert resp.status_code == 302
        assert (
            McpServerConnector.objects.filter(department=department, name="Brave Search").count()
            == 1
        )


class TestMcpDetalhe:
    def test_ok(self, client_logado, connector):
        resp = client_logado.get(reverse("mcp_hub:mcp_detalhe", args=[connector.id]))
        assert resp.status_code == 200
        assert b"Slack Corp" in resp.content


class TestMcpToggle:
    def test_toggle(self, client_logado, connector):
        assert connector.is_active is True
        resp = client_logado.post(reverse("mcp_hub:mcp_toggle", args=[connector.id]))
        assert resp.status_code == 302
        connector.refresh_from_db()
        assert connector.is_active is False


class TestMcpTestarConexao:
    @patch("ferramentas.bridge_mcp.listar_ferramentas")
    def test_ajax_ok(self, mock_listar, client_logado, connector):
        mock_listar.return_value = ["tool1", "tool2"]
        resp = client_logado.post(
            reverse("mcp_hub:mcp_testar", args=[connector.id]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["count"] == 2

    @patch("ferramentas.bridge_mcp.listar_ferramentas")
    def test_ajax_erro(self, mock_listar, client_logado, connector):
        mock_listar.side_effect = RuntimeError("conexao falhou")
        resp = client_logado.post(
            reverse("mcp_hub:mcp_testar", args=[connector.id]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        assert resp.status_code == 400
        data = resp.json()
        assert data["status"] == "error"


class TestMcpRotacionar:
    def test_page(self, client_logado, connector):
        connector.api_key_vault_ref = "enc:old_key"
        connector.save(update_fields=["api_key_vault_ref"])
        resp = client_logado.get(reverse("mcp_hub:mcp_rotacionar", args=[connector.id]))
        assert resp.status_code == 200

    @patch("mcp_hub.views.credential_service")
    def test_post(self, mock_cred, client_logado, connector):
        connector.api_key_vault_ref = "enc:old_key"
        connector.save(update_fields=["api_key_vault_ref"])
        resp = client_logado.post(
            reverse("mcp_hub:mcp_rotacionar", args=[connector.id]),
            {
                "nova_key": "brave_new_key_123",
            },
        )
        assert resp.status_code == 302
        mock_cred.rotacionar_credencial.assert_called_once()

    def test_sem_chave(self, client_logado, connector):
        resp = client_logado.get(reverse("mcp_hub:mcp_rotacionar", args=[connector.id]))
        assert resp.status_code == 302
