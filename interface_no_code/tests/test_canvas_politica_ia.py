# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do canvas único da Política de IA ('PoliticaIADetalheView'). | sha256:21c08e68
# TRACE: politica-ia | Testes do canvas único de Política de IA (view) | sha256:pendente
"""Testes do canvas único da Política de IA (`PoliticaIADetalheView`).

Cobre o contrato da tela única para leigos: GET não cria rascunho em
branco, POST salva por seção, publicação ativa a política e o antigo
fluxo de etapas redireciona para o canvas.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from interface_no_code.models import PoliticaIA
from mcp_hub.models import McpPreset
from multi_tenant.models import Department, Employee, Tenant


@pytest.fixture
def tenant(db):
    tenant = Tenant.objects.create(name="Empresa Canvas")
    # O conftest publica uma política padrão para todo tenant (gate da
    # interface); estes testes verificam que o canvas não cria nada por
    # visita — começam do zero.
    PoliticaIA.objects.filter(tenant=tenant).delete()
    return tenant


@pytest.fixture
def cliente(db, tenant):
    department = Department.objects.create(tenant=tenant, name="Diretoria")
    user = User.objects.create_user(username="sup_canvas", password="senha-123")
    Employee.objects.create(user=user, department=department, is_tenant_admin=True)
    client = Client()
    client.force_login(user)
    return client


class TestGetDoCanvas:
    def test_get_renderiza_sem_criar_rascunho(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        resp = cliente.get(url)
        assert resp.status_code == 200
        # Visita ociosa não polui o histórico de versões.
        assert not PoliticaIA.objects.filter(tenant=tenant).exists()

    def test_get_mostra_as_dez_secoes(self, cliente):
        resp = cliente.get(reverse("interface_no_code:politica_ia_detalhe"))
        conteudo = resp.content.decode()
        for slug in (
            "secao-conformidade",
            "secao-provedores",
            "secao-tools",
            "secao-isolamento",
            "secao-a2a",
            "secao-plugins",
            "secao-skills",
            "secao-autonomia",
            "secao-lgpd",
            "secao-publicacao",
        ):
            assert slug in conteudo, f"seção {slug} ausente do canvas"


class TestSalvamento:
    def test_post_salvar_cria_rascunho_inativo(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        resp = cliente.post(url, {"acao": "salvar", "autonomia_nivel": "autonomo_limite"})
        assert resp.status_code == 302
        rascunho = PoliticaIA.objects.get(tenant=tenant)
        assert rascunho.ativo is False
        assert rascunho.autonomia_nivel == "autonomo_limite"

    def test_post_com_erro_validacao_ancora_na_secao(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        # revisao_periodica_dias inválida cai no default, mas provedor
        # inválido levanta ValueError → erro ancorado na seção.
        resp = cliente.post(
            url,
            {
                "acao": "salvar",
                "ancora": "secao-provedores",
                "provedores_permitidos": "provedor-inexistente",
            },
        )
        assert resp.status_code == 302
        assert "#secao-provedores" in resp.url

    def test_post_repetido_reutiliza_o_mesmo_rascunho(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        cliente.post(url, {"acao": "salvar", "retencao_dias": "60"})
        cliente.post(url, {"acao": "salvar", "retencao_dias": "90"})
        assert PoliticaIA.objects.filter(tenant=tenant).count() == 1

    def test_etapa_antiga_redireciona_para_o_canvas(self, cliente):
        resp = cliente.get(reverse("interface_no_code:politica_ia_etapa", args=["autonomia"]))
        assert resp.status_code == 302
        assert resp.url == reverse("interface_no_code:politica_ia_detalhe")


class TestPresetFinanceiroNoCanvas:
    def test_nubank_aparece_e_pode_ser_selecionado(self, cliente, tenant):
        preset = McpPreset.objects.create(
            nome="Nubank (Oficial)",
            descricao="Conector oficial do Nubank via MCP.",
            categoria="financeiro",
            transport_type="STREAMABLE_HTTP",
            endpoint_url="https://mcp.nubank.com.br/mcp",
            requires_api_key=False,
            oauth_nativo=True,
            is_active=True,
        )
        url = reverse("interface_no_code:politica_ia_detalhe")
        html = cliente.get(url).content.decode()
        assert "Nubank (Oficial)" in html
        assert "OAuth nativo" in html
        assert "Pagamentos exigem aprovação humana" in html

        resp = cliente.post(
            url,
            {
                "acao": "salvar",
                "ancora": "secao-mcp",
                "mcp_habilitado": "on",
                "mcp_categorias_permitidas": ["financeiro"],
                "mcp_presets_permitidos": [str(preset.id)],
            },
        )
        assert resp.status_code == 302
        rascunho = PoliticaIA.objects.get(tenant=tenant)
        assert rascunho.mcp_habilitado is True
        assert str(preset.id) in rascunho.mcp_presets_permitidos_lista
        assert "financeiro" in rascunho.mcp_categorias_lista

    def test_conectores_customizados_exigem_opt_in_no_canvas(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        resp = cliente.post(
            url,
            {
                "acao": "salvar",
                "ancora": "secao-mcp",
                "mcp_habilitado": "on",
                "mcp_conectores_customizados_permitidos": "on",
                "mcp_categorias_permitidas": ["outros"],
            },
        )
        assert resp.status_code == 302
        rascunho = PoliticaIA.objects.get(tenant=tenant)
        assert rascunho.mcp_conectores_customizados_permitidos is True
        assert "outros" in rascunho.mcp_categorias_lista


class TestPublicacao:
    def test_publicar_ativa_a_politica(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        resp = cliente.post(
            url,
            {
                "acao": "publicar",
                "nivel_risco_pl2338": "baixo",
                "autonomia_nivel": "aprovacao_humana",
                "retencao_dias": "30",
                "revisao_periodica_dias": "90",
            },
        )
        assert resp.status_code == 302
        ativa = PoliticaIA.objects.get(tenant=tenant, ativo=True)
        assert ativa.documento_gerado

    def test_publicar_nova_versao_desativa_a_anterior(self, cliente, tenant):
        url = reverse("interface_no_code:politica_ia_detalhe")
        cliente.post(url, {"acao": "publicar", "autonomia_nivel": "leitura_apenas"})
        cliente.post(url, {"acao": "publicar", "autonomia_nivel": "autonomo_limite"})
        assert PoliticaIA.objects.filter(tenant=tenant, ativo=True).count() == 1
        ativa = PoliticaIA.objects.get(tenant=tenant, ativo=True)
        assert ativa.autonomia_nivel == "autonomo_limite"
