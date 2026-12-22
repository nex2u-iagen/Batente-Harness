# TRACE: 008-alta-coesao-baixo-acoplamento | Testes dos servicos MCP Hub (credentials + OAuth refresh). | sha256:09344465
"""Testes dos servicos MCP Hub (credentials + OAuth refresh)."""

from unittest.mock import MagicMock, patch

from mcp_hub.services.credentials import (
    McpCredentialService,
    _build_vault_refs,
    _parse_vault_refs,
)
from permissoes.filtro_saida import SaidaBloqueada


class TestMcpCredentialService:
    def test_is_not_singleton(self):
        s1 = McpCredentialService()
        s2 = McpCredentialService()
        assert isinstance(s1, McpCredentialService)
        assert isinstance(s2, McpCredentialService)

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_salvar_e_obter(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.set_secret.return_value = "vault:tenant_mcp_Brave_api_key"
        mock_v.get_secret.return_value = "brave_key_123"

        svc = McpCredentialService()
        ref = svc.salvar_credencial("t1", "Brave", "api_key", "brave_key_123")
        assert ref == "vault:tenant_mcp_Brave_api_key"
        valor = svc.obter_credencial(ref)
        assert valor == "brave_key_123"

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_rotacionar(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v

        svc = McpCredentialService()
        svc.rotacionar_credencial("vault:old_ref", "new_key_456")
        mock_v.rotate_secret.assert_called_once_with("vault:old_ref", "new_key_456")

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_revogar(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v

        svc = McpCredentialService()
        svc.revogar_credencial("vault:to_revoke")
        mock_v.revoke_secret.assert_called_once_with("vault:to_revoke")

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_mascarar(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.get_secret.return_value = "brave_key_1234567890"

        svc = McpCredentialService()
        mascarado = svc.mascarar_credencial("vault:ref")
        assert "brav" in mascarado
        assert "7890" in mascarado

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_mascarar_curta(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.get_secret.return_value = "abc"

        svc = McpCredentialService()
        mascarado = svc.mascarar_credencial("vault:ref")
        assert mascarado == "***"

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_mascarar_vazia(self, mock_vault):
        svc = McpCredentialService()
        assert svc.mascarar_credencial("") == ""
        assert svc.mascarar_credencial(None) == ""

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_injetar_env_vars(self, mock_vault, db):
        from mcp_hub.models import McpPreset, McpServerConnector
        from multi_tenant.models import Department, Tenant

        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.get_secret.return_value = "my_api_key"

        preset = McpPreset.objects.create(
            nome="Brave",
            descricao="d",
            categoria="busca",
            transport_type="SSE",
            requires_api_key=True,
            api_key_env_var="BRAVE_API_KEY",
        )
        tenant = Tenant.objects.create(name="T")
        dept = Department.objects.create(name="D", tenant=tenant)
        conn = McpServerConnector.objects.create(
            tenant=tenant,
            department=dept,
            name="Brave",
            transport_type="SSE",
            api_key_vault_ref="vault:brave_ref",
            preset_origin=preset,
        )

        svc = McpCredentialService()
        envs = svc.injetar_env_vars(conn)
        assert "BRAVE_API_KEY" in envs
        assert envs["BRAVE_API_KEY"] == "my_api_key"

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_injetar_sem_ref(self, mock_vault, db):
        from mcp_hub.models import McpServerConnector
        from multi_tenant.models import Department, Tenant

        tenant = Tenant.objects.create(name="T2")
        dept = Department.objects.create(name="D2", tenant=tenant)
        conn = McpServerConnector.objects.create(
            tenant=tenant,
            department=dept,
            name="NoKey",
            transport_type="STDIO",
        )

        svc = McpCredentialService()
        envs = svc.injetar_env_vars(conn)
        assert envs == {}


class TestVaultRefsParsing:
    """Testes do parse/serialize de vault refs compostos."""

    def test_parse_vazio(self):
        assert _parse_vault_refs("") == {}

    def test_parse_none(self):
        assert _parse_vault_refs(None) == {}

    def test_parse_json_valido(self):
        refs = {"client_id": "vault:abc", "client_secret": "vault:def"}
        assert _parse_vault_refs(_build_vault_refs(refs)) == refs

    def test_parse_string_invalida(self):
        assert _parse_vault_refs("not-json") == {}

    def test_build_e_parse_roundtrip(self):
        original = {
            "client_id": "vault:t1:mcp_google_client_id:abc123",
            "client_secret": "vault:t1:mcp_google_client_secret:def456",
            "access_token": "vault:t1:mcp_google_access_token:ghi789",
            "refresh_token": "vault:t1:mcp_google_refresh_token:jkl012",
        }
        serialized = _build_vault_refs(original)
        parsed = _parse_vault_refs(serialized)
        assert parsed == original


class TestOAuthCredentials:
    """Testes de salvamento e recuperacao de credenciais OAuth."""

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_salvar_oauth_credentials(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.set_secret.side_effect = [
            "vault:t1:client_id:abc",
            "vault:t1:client_secret:def",
            "vault:t1:access_token:ghi",
            "vault:t1:refresh_token:jkl",
            "vault:t1:token_expiry:mno",
        ]

        svc = McpCredentialService()
        compound = svc.salvar_oauth_credentials(
            tenant_id="t1",
            preset_nome="Google Sheets",
            client_id="my-client-id",
            client_secret="my-secret",
            access_token="ya29.token",
            refresh_token="1//refresh",
            token_expiry=1700000000.0,
        )

        assert "vault:t1:client_id:abc" in compound
        assert "vault:t1:access_token:ghi" in compound
        assert mock_v.set_secret.call_count == 5

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_obter_oauth_credentials(self, mock_vault):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.get_secret.side_effect = [
            "my-client-id",
            "my-secret",
            "ya29.token",
        ]

        compound = _build_vault_refs(
            {
                "client_id": "vault:ref1",
                "client_secret": "vault:ref2",
                "access_token": "vault:ref3",
            }
        )

        svc = McpCredentialService()
        creds = svc.obter_oauth_credentials(compound)
        assert creds["client_id"] == "my-client-id"
        assert creds["client_secret"] == "my-secret"
        assert creds["access_token"] == "ya29.token"

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_obter_auth_headers_streamable_http(self, mock_vault, db):
        from mcp_hub.models import McpServerConnector
        from multi_tenant.models import Department, Tenant

        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.get_secret.side_effect = [
            "my-client-id",
            "my-secret",
            "ya29.valid-token",
            "2099-01-01T00:00:00+00:00",
        ]

        tenant = Tenant.objects.create(name="T3")
        dept = Department.objects.create(name="D3", tenant=tenant)
        compound = _build_vault_refs(
            {
                "client_id": "vault:ref1",
                "client_secret": "vault:ref2",
                "access_token": "vault:ref3",
                "token_expiry": "vault:ref4",
            }
        )
        conn = McpServerConnector.objects.create(
            tenant=tenant,
            department=dept,
            name="Google Sheets",
            transport_type="STREAMABLE_HTTP",
            endpoint_url="https://sheetsmcp.googleapis.com/mcp/v1",
            api_key_vault_ref=compound,
        )

        svc = McpCredentialService()
        headers = svc.obter_auth_headers(conn)
        assert headers["Authorization"] == "Bearer ya29.valid-token"

    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_obter_auth_headers_nao_streamable(self, mock_vault, db):
        from mcp_hub.models import McpServerConnector
        from multi_tenant.models import Department, Tenant

        tenant = Tenant.objects.create(name="T4")
        dept = Department.objects.create(name="D4", tenant=tenant)
        conn = McpServerConnector.objects.create(
            tenant=tenant,
            department=dept,
            name="GitHub",
            transport_type="STDIO",
            api_key_vault_ref="vault:ref",
        )

        svc = McpCredentialService()
        headers = svc.obter_auth_headers(conn)
        assert headers == {}


class TestTokenRefresh:
    """Testes do mecanismo de refresh de token OAuth."""

    @patch("mcp_hub.services.credentials.requisicao_egress")
    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_refresh_google_token(self, mock_vault, mock_post):
        mock_v = MagicMock()
        mock_vault.return_value = mock_v
        mock_v.get_secret.side_effect = [
            "my-client-id",
            "my-secret",
            "old-refresh-token",
            "2020-01-01T00:00:00+00:00",
        ]

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "access_token": "brand-new-token",
            "expires_in": 3600,
        }
        mock_resp.raise_for_status = MagicMock()
        mock_post.return_value = mock_resp

        compound = _build_vault_refs(
            {
                "client_id": "vault:ref1",
                "client_secret": "vault:ref2",
                "refresh_token": "vault:ref3",
                "token_expiry": "vault:ref4",
            }
        )

        svc = McpCredentialService()
        new_token = svc._refresh_google_token(compound)

        assert new_token == "brand-new-token"
        mock_post.assert_called_once()
        call_data = mock_post.call_args[1]["data"]
        assert call_data["grant_type"] == "refresh_token"
        assert call_data["refresh_token"] == "old-refresh-token"

    @staticmethod
    def _compound_nativo() -> str:
        return _build_vault_refs(
            {
                "client_id": "vault:cid",
                "refresh_token": "vault:rt",
                "token_endpoint": "vault:te",
                "resource": "vault:res",
                "access_token": "vault:at",
                "token_expiry": "vault:exp",
            }
        )

    @staticmethod
    def _valores_nativos() -> dict[str, str]:
        return {
            "vault:cid": "client-123",
            "vault:rt": "refresh-antigo",
            "vault:te": "https://mcp.exemplo.com/token",
            "vault:res": "https://mcp.exemplo.com/mcp",
            "vault:at": "access-antigo",
            "vault:exp": "2020-01-01T00:00:00+00:00",
        }

    @patch("mcp_hub.services.credentials.requisicao_egress")
    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_refresh_native_envia_resource_e_rotaciona_refresh(self, mock_vault, mock_post):
        valores = self._valores_nativos()
        mock_v = MagicMock()
        mock_v.get_secret.side_effect = lambda ref: valores[ref]
        mock_vault.return_value = mock_v
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "access_token": "access-novo",
            "refresh_token": "refresh-novo",
            "expires_in": 1800,
        }
        mock_post.return_value = mock_resp

        token = McpCredentialService()._refresh_native_token(self._compound_nativo())

        assert token == "access-novo"
        args, kwargs = mock_post.call_args
        assert args == ("POST", "https://mcp.exemplo.com/token")
        assert kwargs["data"]["grant_type"] == "refresh_token"
        assert kwargs["data"]["resource"] == "https://mcp.exemplo.com/mcp"
        rotacionados = [call.args for call in mock_v.rotate_secret.call_args_list]
        assert ("vault:at", "access-novo") in rotacionados
        assert ("vault:rt", "refresh-novo") in rotacionados

    @patch("mcp_hub.services.credentials.requisicao_egress")
    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_refresh_native_sem_campos_falha_fechado(self, mock_vault, mock_post):
        valores = {"vault:cid": "client-123", "vault:rt": "refresh-antigo"}
        mock_v = MagicMock()
        mock_v.get_secret.side_effect = lambda ref: valores[ref]
        mock_vault.return_value = mock_v
        compound = _build_vault_refs({"client_id": "vault:cid", "refresh_token": "vault:rt"})

        assert McpCredentialService()._refresh_native_token(compound) is None
        assert not mock_post.called

    @patch(
        "mcp_hub.services.credentials.requisicao_egress",
        side_effect=SaidaBloqueada("egress bloqueado"),
    )
    @patch("mcp_hub.services.credentials.obter_adaptador_vault")
    def test_refresh_native_respeita_egress(self, mock_vault, mock_post):
        valores = self._valores_nativos()
        mock_v = MagicMock()
        mock_v.get_secret.side_effect = lambda ref: valores[ref]
        mock_vault.return_value = mock_v

        token = McpCredentialService()._refresh_native_token(self._compound_nativo())

        assert token is None
        assert mock_post.called
        assert not mock_v.rotate_secret.called
