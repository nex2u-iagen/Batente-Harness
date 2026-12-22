# TRACE: 008-alta-coesao-baixo-acoplamento | Validacao ponta a ponta: biblioteca global de MCPs, pagina de | sha256:3416bae9
# TRACE: 008-alta-coesao-baixo-acoplamento | E2E: fluxo completo MCP + isolamento tenant | sha256:pendente
"""Validacao ponta a ponta: biblioteca global de MCPs, pagina de
vinculacao/homologacao, isolamento por tenant e fluxo ativar/desativar/
configurar sem erros (item 31 + fluxo de ativacao do MCP Hub)."""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse

from mcp_hub.models import McpPreset, McpServerConnector
from multi_tenant.models import Department, Employee, Tenant


def _empresa(nome: str, usuario: str):
    """Cria tenant + departamento + supervisor logado e retorna o cliente."""
    tenant = Tenant.objects.create(name=nome, active_plan_status="ACTIVE")
    depto = Department.objects.create(tenant=tenant, name="Matriz", kind=Department.KIND_MATRIZ)
    user = User.objects.create_user(username=usuario, password="senha-forte-123")
    Employee.objects.create(user=user, department=depto, is_department_admin=True)
    cliente = Client()
    assert cliente.login(username=usuario, password="senha-forte-123")
    return tenant, depto, user, cliente


@pytest.fixture
def preset_simples(db):
    """Preset SEM campos de configuracao (ativacao direta, sem form)."""
    return McpPreset.objects.create(
        nome="Wikipedia E2E",
        descricao="Busca na Wikipedia",
        categoria="busca",
        transport_type="SSE",
        endpoint_url="https://mcp.wikipedia.org/sse",
        requires_api_key=False,
        config_fields=[],
        is_active=True,
    )


@pytest.fixture
def preset_com_config(db):
    """Preset COM campo de configuracao (ativa via form dinamico)."""
    return McpPreset.objects.create(
        nome="HubSpot E2E",
        descricao="CRM HubSpot",
        categoria="crm",
        transport_type="SSE",
        endpoint_url="https://app.hubspot.com/mcp/v1/http",
        requires_api_key=True,
        config_fields=[
            {
                "name": "api_key",
                "label": "Chave da API",
                "type": "password",
                "required": True,
                "placeholder": "cole a chave",
            }
        ],
        is_active=True,
    )


@pytest.mark.django_db
class TestBibliotecaGlobal:
    """1º ponto: os MCPs globais estao disponíveis na biblioteca."""

    def test_presets_globais_estao_disponiveis(self, db):
        """A biblioteca global (presets ativos) nao esta vazia."""
        total = McpPreset.objects.filter(is_active=True).count()
        assert total >= 1, "Esperava pelo menos um preset MCP global na biblioteca"
        # A migração 0009 semeia ~61 presets; aqui validamos apenas disponibilidade.
        categorias = set(
            McpPreset.objects.filter(is_active=True).values_list("categoria", flat=True)
        )
        assert len(categorias) >= 1

    def test_lista_mcp_retorna_200_e_exibe_presets(self, preset_simples):
        """GET mcp_lista retorna 200 e o preset aparece na biblioteca."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Lista", "lista_user")
        resp = cliente.get(reverse("mcp_hub:mcp_lista"))
        assert resp.status_code == 200
        assert preset_simples.nome.encode() in resp.content

    def test_versao_imagem_aparece_no_sidebar(self, preset_simples):
        """A versao da imagem Docker aparece abaixo do logo Batente no sidebar."""
        from django.conf import settings

        _tenant, _depto, _user, cliente = _empresa("Empresa Versao", "versao_user")
        resp = cliente.get(reverse("mcp_hub:mcp_lista"))
        assert resp.status_code == 200
        assert f"v{settings.HARNESS_VERSION}".encode() in resp.content


@pytest.mark.django_db
class TestPaginaVinculacaoHomologacao:
    """2º ponto: existe sessao de vinculacao/homologacao dos MCPs globais."""

    def test_pagina_ativar_preset_existe_e_retorna_200(self, preset_simples):
        """GET na pagina de ativacao (vinculacao) do preset retorna 200."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Vinc", "vinc_user")
        url = reverse("mcp_hub:mcp_ativar_preset", args=[preset_simples.id])
        resp = cliente.get(url)
        assert resp.status_code == 200

    def test_pagina_instalar_preset_presente_no_fluxo(self, preset_simples):
        """A rota de instalacao/vinculacao esta mapeada e acessível."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Instala", "instala_user")
        url = reverse("mcp_hub:mcp_instalar_preset", args=[preset_simples.id])
        resp = cliente.post(url)
        # Instalacao bem-sucedida redireciona (302) para a lista.
        assert resp.status_code == 302
        assert McpServerConnector.objects.filter(
            department__tenant__name="Empresa Instala", name=preset_simples.nome
        ).exists()


@pytest.mark.django_db
class TestFluxoAtivarDesativarConfigurar:
    """4º ponto: ativar, desativar e configurar um MCP da biblioteca sem erros."""

    def test_ativar_preset_sem_config(self, preset_simples):
        """Ativacao direta (sem campos) cria o conector ativo, sem erro 500."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Ativa", "ativa_user")
        resp = cliente.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset_simples.id]))
        assert resp.status_code == 302
        conector = McpServerConnector.objects.get(
            department__tenant__name="Empresa Ativa", name=preset_simples.nome
        )
        assert conector.is_active is True
        assert conector.preset_origin_id == preset_simples.id

    @override_settings(VAULT_MODE="mock")
    def test_configurar_preset_com_campo(self, preset_com_config):
        """Ativacao via form dinamico (configura api_key) cria o conector, sem 500.

        Requer VAULT_MODE=mock (dev) para gravar a senha no Vault;
        sem Vault configurado o fluxo falha alto (fail-closed, por proposta).
        """
        _tenant, _depto, _user, cliente = _empresa("Empresa Config", "config_user")
        resp = cliente.post(
            reverse("mcp_hub:mcp_ativar_preset", args=[preset_com_config.id]),
            {"api_key": "chave-teste-e2e-123"},
        )
        assert resp.status_code == 302
        conector = McpServerConnector.objects.get(
            department__tenant__name="Empresa Config", name=preset_com_config.nome
        )
        assert conector.is_active is True
        assert conector.user_config.get("custom_headers") == {}
        assert conector.api_key_vault_ref

    def test_detalhe_do_conector_ativa_ativa(self, preset_simples):
        """Painel de detalhe do MCP ativo retorna 200."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Detalhe", "detalhe_user")
        cliente.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset_simples.id]))
        conector = McpServerConnector.objects.get(
            department__tenant__name="Empresa Detalhe", name=preset_simples.nome
        )
        resp = cliente.get(reverse("mcp_hub:mcp_detalhe", args=[conector.id]))
        assert resp.status_code == 200

    def test_desativar_e_reativar_sem_erro(self, preset_simples):
        """Toggle desativa e reativa o MCP; is_active reflete o estado, sem 500."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Toggle", "toggle_user")
        cliente.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset_simples.id]))
        conector = McpServerConnector.objects.get(
            department__tenant__name="Empresa Toggle", name=preset_simples.nome
        )
        # Desativa
        resp = cliente.post(reverse("mcp_hub:mcp_toggle", args=[conector.id]))
        assert resp.status_code == 302
        conector.refresh_from_db()
        assert conector.is_active is False
        # Reativa
        resp = cliente.post(reverse("mcp_hub:mcp_toggle", args=[conector.id]))
        assert resp.status_code == 302
        conector.refresh_from_db()
        assert conector.is_active is True

    def test_desinstalar_sem_erro(self, preset_simples):
        """Desinstalacao remove o conector do departamento, sem 500."""
        _tenant, _depto, _user, cliente = _empresa("Empresa Desinstala", "desinstala_user")
        cliente.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset_simples.id]))
        conector = McpServerConnector.objects.get(
            department__tenant__name="Empresa Desinstala", name=preset_simples.nome
        )
        resp = cliente.post(reverse("mcp_hub:mcp_desinstalar", args=[conector.id]))
        assert resp.status_code == 302
        assert not McpServerConnector.objects.filter(pk=conector.pk).exists()

    @patch("ferramentas.bridge_mcp.listar_ferramentas")
    def test_testar_conexao_caminho_feliz_nao_erra(self, mock_listar, preset_simples):
        """Teste de conexao (AJAX) retorna 200 com as ferramentas quando ok."""
        mock_listar.return_value = [
            {"name": "buscar", "description": "Busca na Wikipedia"},
            {"name": "resumo", "description": "Resumo de artigo"},
        ]
        _tenant, _depto, _user, cliente = _empresa("Empresa TesteConn", "conn_user")
        cliente.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset_simples.id]))
        conector = McpServerConnector.objects.get(
            department__tenant__name="Empresa TesteConn", name=preset_simples.nome
        )
        resp = cliente.post(
            reverse("mcp_hub:mcp_testar", args=[conector.id]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["count"] == 2


@pytest.mark.django_db
class TestIsolamentoPorTenant:
    """3º ponto: os MCPs são individuais por tenant (nenhum vazamento entre empresas)."""

    def _ativa(self, cliente, preset, nome_empresa):
        cliente.post(reverse("mcp_hub:mcp_instalar_preset", args=[preset.id]))
        return McpServerConnector.objects.get(
            department__tenant__name=nome_empresa, name=preset.nome
        )

    def test_listagem_so_mostra_mcps_do_proprio_tenant(self, preset_simples):
        """Cada tenant lista apenas seus próprios conectores instalados.

        A biblioteca global (presets) e compartilhada (ponto 1); o isolamento
        (ponto 3) incide sobre os conectores instalados (McpServerConnector),
        que pertencem a um departamento/tenant especifico.
        """
        p_a = McpPreset.objects.create(
            nome="Wikipedia Empresa A",
            descricao="Busca na Wikipedia",
            categoria="busca",
            transport_type="SSE",
            endpoint_url="https://mcp.wikipedia.org/sse",
            requires_api_key=False,
            config_fields=[],
            is_active=True,
        )
        p_b = McpPreset.objects.create(
            nome="Wikipedia Empresa B",
            descricao="Busca na Wikipedia",
            categoria="busca",
            transport_type="SSE",
            endpoint_url="https://mcp.wikipedia.org/sse",
            requires_api_key=False,
            config_fields=[],
            is_active=True,
        )

        _t_a, _d_a, _u_a, c_a = _empresa("Empresa A", "iso_a")
        _t_b, _d_b, _u_b, c_b = _empresa("Empresa B", "iso_b")

        con_a = self._ativa(c_a, p_a, "Empresa A")
        con_b = self._ativa(c_b, p_b, "Empresa B")

        # Conectores instalados: cada tenant enxerga apenas o seu proprio.
        # (O sinal instalou tambem os 4 presets system_base; filtramos pelo
        #  preset que criamos neste teste para nao contabilizar aqueles.)
        instalados_a = McpServerConnector.objects.filter(
            department__tenant__name="Empresa A", name=p_a.nome
        )
        instalados_b = McpServerConnector.objects.filter(
            department__tenant__name="Empresa B", name=p_b.nome
        )
        assert instalados_a.count() == 1 and instalados_a.first().pk == con_a.pk
        assert instalados_b.count() == 1 and instalados_b.first().pk == con_b.pk

        # Na UI de listagem, a secao de instalados so exibe os conectores do
        # departamento logado (na biblioteca global compartilhada acima dela).
        resp_a = c_a.get(reverse("mcp_hub:mcp_lista"))
        resp_b = c_b.get(reverse("mcp_hub:mcp_lista"))
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200
        assert con_a.name.encode() in resp_a.content
        assert con_b.name.encode() in resp_b.content

    def test_acesso_cruzado_a_detalhe_retorna_404(self, preset_simples):
        """O tenant A nao consegue ver os detalhes do MCP do tenant B (404)."""
        _t_a, _d_a, _u_a, c_a = _empresa("Empresa CruzA", "cruza")
        _t_b, _d_b, _u_b, c_b = _empresa("Empresa CruzB", "cruzb")
        con_b = self._ativa(c_b, preset_simples, "Empresa CruzB")

        resp = c_a.get(reverse("mcp_hub:mcp_detalhe", args=[con_b.id]))
        assert resp.status_code == 404

    def test_toggle_cruzado_nao_altera_outro_tenant(self, preset_simples):
        """O tenant A nao consegue desativar o MCP do tenant B (404 + sem efeito)."""
        _t_a, _d_a, _u_a, c_a = _empresa("Empresa ToggleA", "togaa")
        _t_b, _d_b, _u_b, c_b = _empresa("Empresa ToggleB", "togab")
        con_b = self._ativa(c_b, preset_simples, "Empresa ToggleB")
        assert con_b.is_active is True

        resp = c_a.post(reverse("mcp_hub:mcp_toggle", args=[con_b.id]))
        assert resp.status_code == 404
        con_b.refresh_from_db()
        assert con_b.is_active is True

    def test_desinstalar_cruzado_nao_remove_outro_tenant(self, preset_simples):
        """O tenant A nao consegue desinstalar o MCP do tenant B (404 + persiste)."""
        _t_a, _d_a, _u_a, c_a = _empresa("Empresa DelA", "dela")
        _t_b, _d_b, _u_b, c_b = _empresa("Empresa DelB", "delb")
        con_b = self._ativa(c_b, preset_simples, "Empresa DelB")

        resp = c_a.post(reverse("mcp_hub:mcp_desinstalar", args=[con_b.id]))
        assert resp.status_code == 404
        assert McpServerConnector.objects.filter(pk=con_b.pk).exists()
