# TRACE: 008-alta-coesao-baixo-acoplamento | Testes OAuth 2.1 nativo MCP. | sha256:cb1264f3
"""Testes do OAuth 2.1 nativo do MCP Hub (Nubank, DCR e PKCE)."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from mcp_hub.models import McpActivationLog, McpPreset, McpServerConnector
from mcp_hub.services.credentials import McpCredentialService, _build_vault_refs
from mcp_hub.services.oauth_nativo import (
    MetadadosOAuth,
    OAuthNativoErro,
    TokenOAuth,
    descobrir_metadados,
    escopos_padrao,
    gerar_pkce,
    issuer_confere,
    mensagem_erro_autorizacao,
    montar_url_autorizacao,
    registrar_cliente,
    trocar_codigo_por_token,
    validar_escopos_concedidos,
)
from multi_tenant.models import Department, Employee, Tenant

META_NUBANK = MetadadosOAuth(
    resource="https://mcp.nubank.com.br/mcp",
    issuer="https://mcp.nubank.com.br",
    authorization_endpoint="https://mcp.nubank.com.br/authorize",
    token_endpoint="https://mcp.nubank.com.br/token",
    registration_endpoint="https://mcp.nubank.com.br/register",
    scopes_supported=("agent:read", "agent:write:payment", "agent:admin"),
)


def _resposta(status: int, payload: dict | None = None, url: str = "https://mcp.nubank.com.br"):
    return httpx.Response(
        status,
        json=payload or {},
        request=httpx.Request("POST", url),
    )


@pytest.fixture
def tenant(db):
    return Tenant.objects.create(name="Empresa OAuth")


@pytest.fixture
def department(tenant):
    return Department.objects.create(name="Financeiro", tenant=tenant)


@pytest.fixture
def supervisor(department):
    user = User.objects.create_user(username="sup_oauth", password="senha-forte-123")
    emp = Employee.objects.create(user=user, department=department, is_department_admin=True)
    return user, emp


@pytest.fixture
def client_logado(supervisor):
    user, _emp = supervisor
    # RFC 8252: o redirect do Batente em dev é HTTP apenas em loopback.
    c = Client(HTTP_HOST="localhost")
    c.force_login(user)
    return c


@pytest.fixture
def nubank_preset(db):
    return McpPreset.objects.create(
        nome="Nubank (Oficial)",
        descricao="Conector oficial do Nubank via MCP.",
        categoria="financeiro",
        icon="💜",
        transport_type="STREAMABLE_HTTP",
        endpoint_url="https://mcp.nubank.com.br/mcp",
        requires_api_key=False,
        api_key_env_var="",
        config_fields=[],
        oauth_nativo=True,
        is_active=True,
    )


def _iniciar_fluxo(client, preset, *, registrar_retorno=None):
    retorno = registrar_retorno or {"client_id": "client-123", "client_secret": ""}
    with (
        patch(
            "mcp_hub.services.oauth_nativo.descobrir_metadados",
            return_value=META_NUBANK,
        ),
        patch(
            "mcp_hub.services.oauth_nativo.registrar_cliente",
            return_value=retorno,
        ) as mock_registrar,
    ):
        resp = client.post(reverse("mcp_hub:mcp_oauth_iniciar", args=[preset.id]))
    return resp, mock_registrar


def _state_da_url(resp) -> str:
    parametros = parse_qs(urlsplit(resp["Location"]).query)
    return parametros["state"][0]


class TestPresetNubankOficial:
    @pytest.fixture(autouse=True)
    def seed(self, db):
        from django.core.management import call_command

        call_command("seed_mcp_presets", verbosity=0)

    def test_preset_nubank_semeado_com_dados_oficiais(self):
        preset = McpPreset.objects.get(nome="Nubank (Oficial)")
        assert preset.categoria == "financeiro"
        assert preset.transport_type == "STREAMABLE_HTTP"
        assert preset.endpoint_url == "https://mcp.nubank.com.br/mcp"
        assert preset.requires_api_key is False
        assert preset.config_fields == []
        assert preset.oauth_nativo is True
        assert preset.is_active is True


class TestDescobertaEDcr:
    def test_descoberta_rfc9728_e_rfc8414(self):
        def fake_http(metodo, url, **kwargs):
            assert metodo == "GET"
            if url == "https://mcp.nubank.com.br/.well-known/oauth-protected-resource/mcp":
                return _resposta(404, url=url)
            if url == "https://mcp.nubank.com.br/.well-known/oauth-protected-resource":
                return _resposta(
                    200,
                    {
                        "resource": "https://mcp.nubank.com.br/mcp",
                        "authorization_servers": ["https://mcp.nubank.com.br"],
                        "scopes_supported": [
                            "agent:read",
                            "agent:write:payment",
                            "agent:admin",
                        ],
                    },
                    url=url,
                )
            if url == "https://mcp.nubank.com.br/.well-known/oauth-authorization-server":
                return _resposta(
                    200,
                    {
                        "issuer": "https://mcp.nubank.com.br",
                        "authorization_endpoint": "https://mcp.nubank.com.br/authorize",
                        "token_endpoint": "https://mcp.nubank.com.br/token",
                        "registration_endpoint": "https://mcp.nubank.com.br/register",
                        "code_challenge_methods_supported": ["S256"],
                        "scopes_supported": [
                            "agent:read",
                            "agent:write:payment",
                            "agent:admin",
                        ],
                    },
                    url=url,
                )
            raise AssertionError(f"URL inesperada: {url}")

        with patch("mcp_hub.services.oauth_nativo._http", side_effect=fake_http):
            meta = descobrir_metadados("https://mcp.nubank.com.br/mcp")

        assert meta == META_NUBANK
        assert escopos_padrao(meta) == ["agent:read"]

    def test_descoberta_recusa_resource_divergente(self):
        def fake_http(metodo, url, **kwargs):
            if "protected-resource" in url:
                return _resposta(
                    200,
                    {
                        "resource": "https://outro.exemplo.com/mcp",
                        "authorization_servers": ["https://mcp.nubank.com.br"],
                    },
                    url=url,
                )
            raise AssertionError(f"URL inesperada: {url}")

        with (
            patch("mcp_hub.services.oauth_nativo._http", side_effect=fake_http),
            pytest.raises(OAuthNativoErro, match="recurso diferente"),
        ):
            descobrir_metadados("https://mcp.nubank.com.br/mcp")

    def test_descoberta_recusa_issuer_divergente_nos_metadados_do_as(self):
        def fake_http(metodo, url, **kwargs):
            if "protected-resource" in url:
                return _resposta(
                    200,
                    {
                        "resource": "https://mcp.nubank.com.br/mcp",
                        "authorization_servers": ["https://mcp.nubank.com.br"],
                    },
                    url=url,
                )
            if "oauth-authorization-server" in url:
                return _resposta(
                    200,
                    {
                        "issuer": "https://evil.example",
                        "authorization_endpoint": "https://evil.example/authorize",
                        "token_endpoint": "https://evil.example/token",
                        "registration_endpoint": "https://evil.example/register",
                        "code_challenge_methods_supported": ["S256"],
                    },
                    url=url,
                )
            raise AssertionError(f"URL inesperada: {url}")

        with (
            patch("mcp_hub.services.oauth_nativo._http", side_effect=fake_http),
            pytest.raises(OAuthNativoErro, match="emissor inesperado"),
        ):
            descobrir_metadados("https://mcp.nubank.com.br/mcp")

    def test_dcr_registra_cliente_publico_com_pkce_e_escopo_minimo(self):
        capturado = {}

        def fake_http(metodo, url, **kwargs):
            capturado.update({"metodo": metodo, "url": url, **kwargs})
            return _resposta(201, {"client_id": "0ff77100"}, url=url)

        with patch("mcp_hub.services.oauth_nativo._http", side_effect=fake_http):
            cliente = registrar_cliente(
                META_NUBANK,
                redirect_uri="https://app.batente.local/mcp/oauth/callback/",
                escopos=["agent:read"],
                client_name="Batente - Nubank (Oficial)",
            )

        assert cliente == {"client_id": "0ff77100", "client_secret": ""}
        assert capturado["url"] == "https://mcp.nubank.com.br/register"
        assert capturado["json"] == {
            "client_name": "Batente - Nubank (Oficial)",
            "redirect_uris": ["https://app.batente.local/mcp/oauth/callback/"],
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": "agent:read",
        }

    def test_dcr_recusa_redirect_http_fora_de_loopback(self):
        with pytest.raises(OAuthNativoErro, match="HTTPS"):
            registrar_cliente(
                META_NUBANK,
                redirect_uri="http://app.batente.local/mcp/oauth/callback/",
            )

    def test_dcr_aceita_loopback_http(self):
        with patch(
            "mcp_hub.services.oauth_nativo._http",
            return_value=_resposta(201, {"client_id": "local-client"}),
        ) as mock_http:
            cliente = registrar_cliente(
                META_NUBANK,
                redirect_uri="http://localhost:8000/mcp/oauth/callback/",
            )
        assert cliente["client_id"] == "local-client"
        assert mock_http.call_args.kwargs["json"]["redirect_uris"] == [
            "http://localhost:8000/mcp/oauth/callback/"
        ]

    def test_pkce_s256(self):
        verifier, challenge = gerar_pkce()
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        esperado = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        assert challenge == esperado
        assert verifier != challenge

    def test_validar_escopos_concedidos_rejeita_escopo_alem_do_solicitado(self):
        assert validar_escopos_concedidos(["agent:read"], "agent:read") is True
        assert validar_escopos_concedidos(["agent:read"], "") is True
        assert validar_escopos_concedidos(["agent:read"], "agent:read agent:write:payment") is False

    def test_url_autorizacao_tem_state_pkce_resource_e_escopo(self):
        url = montar_url_autorizacao(
            META_NUBANK,
            client_id="client-123",
            redirect_uri="https://app.batente.local/mcp/oauth/callback/",
            state="state-seguro",
            code_challenge="desafio",
            escopos=["agent:read"],
        )
        partes = urlsplit(url)
        params = parse_qs(partes.query)
        assert (
            f"{partes.scheme}://{partes.netloc}{partes.path}" == META_NUBANK.authorization_endpoint
        )
        assert params["response_type"] == ["code"]
        assert params["client_id"] == ["client-123"]
        assert params["redirect_uri"] == ["https://app.batente.local/mcp/oauth/callback/"]
        assert params["state"] == ["state-seguro"]
        assert params["code_challenge"] == ["desafio"]
        assert params["code_challenge_method"] == ["S256"]
        assert params["resource"] == ["https://mcp.nubank.com.br/mcp"]
        assert params["scope"] == ["agent:read"]

    def test_troca_code_por_token_envia_pkce_e_resource(self):
        capturado = {}

        def fake_http(metodo, url, **kwargs):
            capturado.update({"metodo": metodo, "url": url, **kwargs})
            return _resposta(
                200,
                {
                    "access_token": "nu-token",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "scope": "agent:read",
                },
                url=url,
            )

        with patch("mcp_hub.services.oauth_nativo._http", side_effect=fake_http):
            token = trocar_codigo_por_token(
                META_NUBANK,
                code="code-abc",
                redirect_uri="https://app.batente.local/mcp/oauth/callback/",
                client_id="client-123",
                code_verifier="verifier-xyz",
            )

        assert token == TokenOAuth(
            access_token="nu-token",
            token_type="Bearer",
            expires_in=3600,
            refresh_token="",
            scope="agent:read",
        )
        assert capturado["url"] == "https://mcp.nubank.com.br/token"
        assert capturado["data"] == {
            "grant_type": "authorization_code",
            "code": "code-abc",
            "redirect_uri": "https://app.batente.local/mcp/oauth/callback/",
            "client_id": "client-123",
            "code_verifier": "verifier-xyz",
            "resource": "https://mcp.nubank.com.br/mcp",
        }

    def test_token_type_nao_bearer_e_recusado(self):
        with (
            patch(
                "mcp_hub.services.oauth_nativo._http",
                return_value=_resposta(200, {"access_token": "x", "token_type": "mac"}),
            ),
            pytest.raises(OAuthNativoErro, match="tipo de token"),
        ):
            trocar_codigo_por_token(
                META_NUBANK,
                code="c",
                redirect_uri="https://app.batente.local/mcp/oauth/callback/",
                client_id="client",
                code_verifier="v",
            )

    def test_issuer_confere_ignora_apenas_barra_final(self):
        assert issuer_confere("https://mcp.nubank.com.br", "https://mcp.nubank.com.br/")
        assert not issuer_confere("https://mcp.nubank.com.br.evil.com", META_NUBANK.issuer)
        assert not issuer_confere("", META_NUBANK.issuer)

    def test_mensagem_access_denied_e_amigavel(self):
        msg = mensagem_erro_autorizacao("access_denied")
        assert "cancelada ou negada" in msg
        assert "Nenhuma credencial foi alterada" in msg

    def test_revogar_oauth_credentials_e_best_effort(self):
        vault = MagicMock()
        vault.revoke_secret.side_effect = [None, RuntimeError("falha")]
        compound = json.dumps({"access_token": "t:1", "client_id": "t:2", "refresh_token": "t:3"})
        with patch("mcp_hub.services.credentials.obter_adaptador_vault", return_value=vault):
            McpCredentialService().revogar_oauth_credentials(compound)
        assert vault.revoke_secret.call_count == 3

    def test_salvar_oauth_credentials_marca_provider_nativo(self):
        vault = MagicMock()
        vault.set_secret.side_effect = lambda tenant, nome, valor: f"vault:{nome}"
        with patch("mcp_hub.services.credentials.obter_adaptador_vault", return_value=vault):
            compound = McpCredentialService().salvar_oauth_credentials(
                tenant_id="tenant-1",
                preset_nome="Nubank (Oficial)",
                client_id="client-123",
                client_secret="",
                access_token="token-nubank",
                refresh_token="",
                token_expiry=4102444800.0,
                provider="native",
            )

        refs = json.loads(compound)
        assert refs["oauth_provider"].endswith("_oauth_provider")
        assert refs["access_token"].endswith("_access_token")
        assert refs["client_id"].endswith("_client_id")
        assert refs["token_expiry"].endswith("_token_expiry")

    def test_token_nativo_expirado_nao_tenta_refresh_google(self):
        valores = {
            "vault:access_token": "token-expirado",
            "vault:token_expiry": "2020-01-01T00:00:00+00:00",
            "vault:oauth_provider": "native",
        }
        vault = MagicMock()
        vault.get_secret.side_effect = lambda ref: valores[ref]
        compound = _build_vault_refs(
            {
                "access_token": "vault:access_token",
                "token_expiry": "vault:token_expiry",
                "oauth_provider": "vault:oauth_provider",
            }
        )

        with (
            patch("mcp_hub.services.credentials.obter_adaptador_vault", return_value=vault),
            patch.object(McpCredentialService, "_refresh_google_token") as mock_google,
        ):
            token = McpCredentialService().obter_access_token(compound)

        assert token == ""
        assert not mock_google.called


class TestFluxoOAuthNativoViews:
    def test_biblioteca_mcp_mostra_nubank_com_oauth_nativo(self, client_logado, nubank_preset):
        resp = client_logado.get(reverse("mcp_hub:mcp_lista") + "?q=Nubank")
        assert resp.status_code == 200
        html = resp.content.decode()
        assert "Nubank (Oficial)" in html
        assert "OAuth nativo" in html
        assert "Conectar" in html
        assert reverse("mcp_hub:mcp_instalar_preset", args=[nubank_preset.id]) in html

    def test_instalar_preset_oauth_redireciona_para_ativacao_sem_criar(
        self, client_logado, department, nubank_preset
    ):
        resp = client_logado.post(reverse("mcp_hub:mcp_instalar_preset", args=[nubank_preset.id]))
        assert resp.status_code == 302
        assert resp["Location"] == reverse("mcp_hub:mcp_ativar_preset", args=[nubank_preset.id])
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_ativar_preset_oauth_mostra_instrucoes_e_post_nao_cria(
        self, client_logado, department, nubank_preset
    ):
        url = reverse("mcp_hub:mcp_ativar_preset", args=[nubank_preset.id])
        resp = client_logado.get(url)
        assert resp.status_code == 200
        conteudo = resp.content.decode()
        assert "Conexao OAuth oficial" in conteudo
        assert "Conectar com Nubank (Oficial)" in conteudo
        assert "nao pede senha, PIN ou codigo" in conteudo
        assert reverse("mcp_hub:mcp_oauth_iniciar", args=[nubank_preset.id]) in conteudo

        resp_post = client_logado.post(url, {"api_key": "nao-deve-criar"})
        assert resp_post.status_code == 200
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_iniciar_salva_pending_e_redireciona_para_autorizacao(
        self, client_logado, nubank_preset
    ):
        resp, mock_registrar = _iniciar_fluxo(client_logado, nubank_preset)
        assert resp.status_code == 302
        partes = urlsplit(resp["Location"])
        params = parse_qs(partes.query)
        assert f"{partes.scheme}://{partes.netloc}{partes.path}" == (
            "https://mcp.nubank.com.br/authorize"
        )
        assert params["response_type"] == ["code"]
        assert params["client_id"] == ["client-123"]
        assert params["code_challenge_method"] == ["S256"]
        assert params["resource"] == ["https://mcp.nubank.com.br/mcp"]
        assert params["scope"] == ["agent:read"]
        assert params["redirect_uri"][0].endswith("/mcp/oauth/callback/")
        assert "code_verifier" not in params

        state = params["state"][0]
        pendente = client_logado.session["mcp_oauth_nativo_pendentes"][state]
        assert pendente["code_verifier"]
        assert pendente["preset_id"] == str(nubank_preset.id)
        assert pendente["client_id"] == "client-123"
        assert mock_registrar.call_args.kwargs["escopos"] == ["agent:read"]

    def test_callback_sucesso_cria_conector_e_registra_oauth(
        self, client_logado, department, nubank_preset
    ):
        resp_inicio, _ = _iniciar_fluxo(client_logado, nubank_preset)
        state = _state_da_url(resp_inicio)

        cred_service = MagicMock()
        cred_service.salvar_oauth_credentials.return_value = '{"access_token":"vault:tok"}'
        with (
            patch("mcp_hub.views_oauth.credential_service", cred_service),
            patch(
                "mcp_hub.services.oauth_nativo.trocar_codigo_por_token",
                return_value=TokenOAuth(
                    access_token="token-nubank",
                    expires_in=3600,
                    refresh_token="",
                    scope="agent:read",
                ),
            ) as mock_trocar,
        ):
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback")
                + f"?state={state}&code=code-ok&iss=https://mcp.nubank.com.br"
            )

        assert resp.status_code == 302
        connector = McpServerConnector.objects.get(department=department, name=nubank_preset.nome)
        assert resp["Location"] == reverse("mcp_hub:mcp_detalhe", args=[connector.id])
        assert connector.transport_type == "STREAMABLE_HTTP"
        assert connector.endpoint_url == "https://mcp.nubank.com.br/mcp"
        assert connector.preset_origin == nubank_preset
        assert connector.api_key_vault_ref == '{"access_token":"vault:tok"}'
        assert connector.is_active is True
        assert connector.health_status == "unknown"
        assert McpActivationLog.objects.filter(connector_id=connector.id, metodo="oauth").exists()
        cred_service.salvar_oauth_credentials.assert_called_once()
        kwargs = cred_service.salvar_oauth_credentials.call_args.kwargs
        assert kwargs["client_id"] == "client-123"
        assert kwargs["access_token"] == "token-nubank"
        assert kwargs["token_expiry"] > 0
        assert kwargs["provider"] == "native"
        assert mock_trocar.call_args.kwargs["code"] == "code-ok"
        assert mock_trocar.call_args.kwargs["code_verifier"]

        # Replay do mesmo state e recusado (consumido uma unica vez).
        with patch("mcp_hub.services.oauth_nativo.trocar_codigo_por_token") as mock_trocar_replay:
            resp_replay = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback") + f"?state={state}&code=code-ok"
            )
        assert resp_replay.status_code == 302
        assert resp_replay["Location"] == reverse("mcp_hub:mcp_lista")
        assert not mock_trocar_replay.called
        assert (
            McpServerConnector.objects.filter(
                department=department, name=nubank_preset.nome
            ).count()
            == 1
        )

    def test_callback_access_denied_nao_cria_conector(
        self, client_logado, department, nubank_preset
    ):
        resp_inicio, _ = _iniciar_fluxo(client_logado, nubank_preset)
        state = _state_da_url(resp_inicio)
        with patch("mcp_hub.services.oauth_nativo.trocar_codigo_por_token") as mock_trocar:
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback") + f"?error=access_denied&state={state}"
            )
        assert resp.status_code == 302
        assert resp["Location"] == reverse("mcp_hub:mcp_ativar_preset", args=[nubank_preset.id])
        assert not mock_trocar.called
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_callback_state_invalido_nao_troca_token(
        self, client_logado, department, nubank_preset
    ):
        with patch("mcp_hub.services.oauth_nativo.trocar_codigo_por_token") as mock_trocar:
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback") + "?state=state-inexistente&code=code-ok"
            )
        assert resp.status_code == 302
        assert resp["Location"] == reverse("mcp_hub:mcp_lista")
        assert not mock_trocar.called
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_callback_issuer_divergente_nao_troca_token(
        self, client_logado, department, nubank_preset
    ):
        resp_inicio, _ = _iniciar_fluxo(client_logado, nubank_preset)
        state = _state_da_url(resp_inicio)
        with patch("mcp_hub.services.oauth_nativo.trocar_codigo_por_token") as mock_trocar:
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback")
                + f"?state={state}&code=code-ok&iss=https://evil.example"
            )
        assert resp.status_code == 302
        assert not mock_trocar.called
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_callback_escopo_alem_do_solicitado_nao_salva_credencial(
        self, client_logado, department, nubank_preset
    ):
        resp_inicio, _ = _iniciar_fluxo(client_logado, nubank_preset)
        state = _state_da_url(resp_inicio)
        cred_service = MagicMock()
        with (
            patch("mcp_hub.views_oauth.credential_service", cred_service),
            patch(
                "mcp_hub.services.oauth_nativo.trocar_codigo_por_token",
                return_value=TokenOAuth(
                    access_token="token-nubank",
                    expires_in=3600,
                    refresh_token="",
                    scope="agent:read agent:admin",
                ),
            ),
        ):
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback")
                + f"?state={state}&code=code-ok&iss=https://mcp.nubank.com.br"
            )
        assert resp.status_code == 302
        assert not cred_service.salvar_oauth_credentials.called
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_callback_com_departamento_trocado_na_sessao_e_recusado(
        self, client_logado, department, nubank_preset
    ):
        resp_inicio, _ = _iniciar_fluxo(client_logado, nubank_preset)
        state = _state_da_url(resp_inicio)
        sessao = client_logado.session
        pendentes = sessao["mcp_oauth_nativo_pendentes"]
        pendentes[state]["department_id"] = str(uuid.uuid4())
        sessao["mcp_oauth_nativo_pendentes"] = pendentes
        sessao.save()

        with patch("mcp_hub.services.oauth_nativo.trocar_codigo_por_token") as mock_trocar:
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback") + f"?state={state}&code=code-ok"
            )
        assert resp.status_code == 302
        assert resp["Location"] == reverse("mcp_hub:mcp_lista")
        assert not mock_trocar.called
        assert not McpServerConnector.objects.filter(
            department=department, name=nubank_preset.nome
        ).exists()

    def test_reconectar_atualiza_token_e_revoga_referencia_antiga(
        self, client_logado, tenant, department, nubank_preset
    ):
        ref_antiga = json.dumps({"access_token": "vault:old", "client_id": "vault:old-client"})
        connector = McpServerConnector.objects.create(
            tenant=tenant,
            department=department,
            name=nubank_preset.nome,
            transport_type="STREAMABLE_HTTP",
            endpoint_url=nubank_preset.endpoint_url,
            api_key_vault_ref=ref_antiga,
            preset_origin=nubank_preset,
            health_status="error",
            is_active=True,
        )

        with (
            patch(
                "mcp_hub.services.oauth_nativo.descobrir_metadados",
                return_value=META_NUBANK,
            ),
            patch(
                "mcp_hub.services.oauth_nativo.registrar_cliente",
                return_value={"client_id": "client-novo", "client_secret": ""},
            ),
        ):
            resp_inicio = client_logado.post(
                reverse("mcp_hub:mcp_oauth_reconectar", args=[connector.id])
            )
        assert resp_inicio.status_code == 302
        state = _state_da_url(resp_inicio)

        cred_service = MagicMock()
        cred_service.salvar_oauth_credentials.return_value = '{"access_token":"vault:new"}'
        with (
            patch("mcp_hub.views_oauth.credential_service", cred_service),
            patch(
                "mcp_hub.services.oauth_nativo.trocar_codigo_por_token",
                return_value=TokenOAuth(access_token="token-renovado", expires_in=1800),
            ),
        ):
            resp = client_logado.get(
                reverse("mcp_hub:mcp_oauth_callback")
                + f"?state={state}&code=code-novo&iss=https://mcp.nubank.com.br"
            )

        assert resp.status_code == 302
        connector.refresh_from_db()
        assert connector.api_key_vault_ref == '{"access_token":"vault:new"}'
        assert connector.health_status == "unknown"
        assert connector.last_health_check is None
        assert connector.preset_origin == nubank_preset
        assert connector.transport_type == "STREAMABLE_HTTP"
        assert connector.is_active is True
        assert (
            McpServerConnector.objects.filter(
                department=department, name=nubank_preset.nome
            ).count()
            == 1
        )
        cred_service.revogar_oauth_credentials.assert_called_once_with(ref_antiga)

    def test_detalhe_oauth_mostra_reconectar_e_nao_rotacionar(
        self, client_logado, tenant, department, nubank_preset
    ):
        connector = McpServerConnector.objects.create(
            tenant=tenant,
            department=department,
            name=nubank_preset.nome,
            transport_type="STREAMABLE_HTTP",
            endpoint_url=nubank_preset.endpoint_url,
            api_key_vault_ref='{"access_token":"vault:tok"}',
            preset_origin=nubank_preset,
            is_active=True,
        )
        resp = client_logado.get(reverse("mcp_hub:mcp_detalhe", args=[connector.id]))
        assert resp.status_code == 200
        conteudo = resp.content.decode()
        assert "Autorizacao OAuth nativa" in conteudo
        assert reverse("mcp_hub:mcp_oauth_reconectar", args=[connector.id]) in conteudo
        assert reverse("mcp_hub:mcp_rotacionar", args=[connector.id]) not in conteudo


@pytest.mark.django_db
def test_reconectar_conector_de_outro_tenant_retorna_404(duas_empresas):
    preset = McpPreset.objects.create(
        nome="Nubank (Oficial)",
        descricao="Conector oficial do Nubank via MCP.",
        categoria="financeiro",
        transport_type="STREAMABLE_HTTP",
        endpoint_url="https://mcp.nubank.com.br/mcp",
        oauth_nativo=True,
        is_active=True,
    )
    connector_b = McpServerConnector.objects.create(
        tenant=duas_empresas.b.tenant,
        department=duas_empresas.b.departamento,
        name=preset.nome,
        transport_type="STREAMABLE_HTTP",
        endpoint_url=preset.endpoint_url,
        preset_origin=preset,
    )
    url = reverse("mcp_hub:mcp_oauth_reconectar", args=[connector_b.id])
    assert duas_empresas.a.cliente.post(url).status_code == 404
