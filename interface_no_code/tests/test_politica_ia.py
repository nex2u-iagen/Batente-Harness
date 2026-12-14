# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do service e modelo da Política de IA. | sha256:f6eb8ef2
# TRACE: politica-ia | Testes da Política de IA (service + modelo) | sha256:pendente
"""Testes do service e modelo da Política de IA.

Parte dos testes usa ``db`` (banco de teste); parte é pura (validações,
geração de minuta). Se não houver Postgres disponível, apenas os testes puros
serão executados.
"""

import pytest

from interface_no_code.models import PoliticaIA
from interface_no_code.services.politica_ia import (
    CATEGORIAS_TOOLS_VALIDAS,
    PERMISSOES_PLUGIN_VALIDAS,
    PROVEDORES_VALIDOS,
    gerar_minuta,
    validar_categorias_tools,
    validar_permissoes_plugin,
    validar_provedores,
)

# ── Validações puras (sem banco) ─────────────────────────────────────────


def test_validar_provedores_aceita_conhecidos():
    resultado = validar_provedores(["openai", "ollama"])
    assert resultado == ["openai", "ollama"]


def test_validar_provedores_rejeita_desconhecido():
    with pytest.raises(ValueError, match="não reconhecidos"):
        validar_provedores(["provedor_inexistente"])


def test_validar_provedores_vazio_valido():
    assert validar_provedores([]) == []


def test_provedores_validos_contem_byok_e_plataforma():
    assert "openai" in PROVEDORES_VALIDOS
    assert "ollama" in PROVEDORES_VALIDOS
    assert "anthropic" in PROVEDORES_VALIDOS  # plataforma


def test_validar_categorias_tools_aceita_validas():
    assert validar_categorias_tools(["leitura", "escrita"]) == ["leitura", "escrita"]


def test_validar_categorias_tools_rejeita_invalida():
    with pytest.raises(ValueError):
        validar_categorias_tools(["categoria_inexistente"])


def test_validar_permissoes_plugin_aceita_validas():
    assert validar_permissoes_plugin(["sandbox:execute", "network:egress"]) == [
        "sandbox:execute",
        "network:egress",
    ]


def test_validar_permissoes_plugin_rejeita_invalida():
    with pytest.raises(ValueError):
        validar_permissoes_plugin(["permissao_inexistente"])


# ── Minuta gerada ────────────────────────────────────────────────────────


def test_gerar_minuta_contem_secoes_obrigatorias():
    politica = PoliticaIA(
        versao=1,
        provedores_permitidos="openai",
        categorias_tools_permitidas="leitura",
        tools_proibidas="exclusao_banco",
        micro_vm_obrigatorio=True,
        rede_externa_permitida=False,
        autonomia_nivel="aprovacao_humana",
        requer_aprovacao_mutacao=True,
        dados_sensiveis_externo_permitido=False,
        anonimizacao_obrigatoria=True,
        retencao_dias=30,
        nivel_risco_pl2338="medio",
        iso_42001_alinhado=True,
        auditoria_obrigatoria=True,
        revisao_periodica_dias=90,
        a2a_habilitado=False,
        a2a_autenticacao_obrigatoria=True,
        plugin_habilitado=False,
        plugin_classificacao_maxima="baixo",
        plugin_checksum_obrigatorio=True,
        skill_habilitada=False,
        skill_scan_estatico_obrigatorio=True,
        skill_apenas_sistema_sensivel=True,
    )
    minuta = gerar_minuta("Empresa Teste", politica)

    assert "POLÍTICA DE IA — Tenant: Empresa Teste" in minuta
    assert "LGPD" in minuta
    assert "PL 2338/2023" in minuta
    assert "ISO/IEC 42001" in minuta
    assert "openai" in minuta
    assert "exclusao_banco" in minuta
    assert "Menor privilégio" in minuta
    assert "Não" in minuta  # dados sensíveis não permitido


# ── Modelo ───────────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_politica_ia_propriedades(db):
    from django.contrib.auth.models import User

    from multi_tenant.models import Tenant

    tenant = Tenant.objects.create(name="Empresa Teste", active_plan_status="ACTIVE")
    user = User.objects.create_user(username="admin_teste", password="x")

    politica = PoliticaIA.objects.create(
        tenant=tenant,
        versao=1,
        ativo=True,
        provedores_permitidos="openai,ollama",
        categorias_tools_permitidas="leitura,escrita",
        tools_proibidas="shell_exec",
        atualizado_por=user,
    )

    assert politica.provedores_lista == ["openai", "ollama"]
    assert politica.categorias_tools_lista == ["leitura", "escrita"]
    assert politica.tools_proibidas_lista == ["shell_exec"]
    assert politica.ativo is True
    assert str(politica) == f"Política IA v1 ({tenant.name}) — ativa"


@pytest.mark.django_db
def test_politica_ia_to_dict(db):
    from multi_tenant.models import Tenant

    tenant = Tenant.objects.create(name="Empresa Dict", active_plan_status="ACTIVE")
    politica = PoliticaIA.objects.create(
        tenant=tenant,
        versao=2,
        ativo=True,
        provedores_permitidos="openai",
        rede_externa_permitida=True,
    )

    d = politica.to_dict()
    assert d["versao"] == 2
    assert d["provedores_permitidos"] == ["openai"]
    assert d["rede_externa_permitida"] is True
    assert "a2a_habilitado" in d
    assert "plugin_habilitado" in d
    assert "skill_habilitada" in d


@pytest.mark.django_db
def test_politica_ia_apenas_uma_ativa_por_tenant(db):
    from multi_tenant.models import Tenant

    tenant = Tenant.objects.create(name="Empresa Única", active_plan_status="ACTIVE")
    p1 = PoliticaIA.objects.create(tenant=tenant, versao=1, ativo=True)
    p2 = PoliticaIA.objects.create(tenant=tenant, versao=2, ativo=True)

    p1.refresh_from_db()
    assert p1.ativo is False
    assert p2.ativo is True


# ── Constants ────────────────────────────────────────────────────────────


def test_constantes_nao_vazias():
    assert len(PROVEDORES_VALIDOS) > 0
    assert len(CATEGORIAS_TOOLS_VALIDAS) > 0
    assert len(PERMISSOES_PLUGIN_VALIDAS) > 0


# ── Isolamento: não publicar promessa que o host não honra (issue #9) ────


@pytest.mark.django_db
def test_publicar_recusa_micro_vm_indisponivel(db, settings):
    """Publicar exigindo micro-VM sem provedor microVM é recusado (fail-closed)."""
    from multi_tenant.models import Tenant

    from interface_no_code.services.politica_ia import publicar

    tenant = Tenant.objects.create(name="Empresa Isolamento", active_plan_status="ACTIVE")
    politica = PoliticaIA.objects.create(tenant=tenant, versao=1, micro_vm_obrigatorio=True)
    settings.SANDBOX_PROVIDER = "docker"

    with pytest.raises(ValueError, match="Não é possível publicar"):
        publicar(politica)

    politica.refresh_from_db()
    assert politica.ativo is False


@pytest.mark.django_db
def test_publicar_libera_quando_nao_exige_isolamento(db, settings):
    from multi_tenant.models import Tenant

    from interface_no_code.services.politica_ia import publicar

    settings.SANDBOX_PROVIDER = "provedor-inexistente"
    tenant = Tenant.objects.create(name="Empresa Sem Isolamento", active_plan_status="ACTIVE")
    politica = PoliticaIA.objects.create(tenant=tenant, versao=1)

    publicada = publicar(politica)

    assert publicada.ativo is True


@pytest.mark.django_db
def test_aplicar_secao_isolamento_recusa_exigencia_indisponivel(db, settings):
    """A seção não é salva parcialmente quando o isolamento não está disponível."""
    from django.http import QueryDict

    from interface_no_code.views_ia import _aplicar_secao
    from multi_tenant.models import Tenant

    tenant = Tenant.objects.create(name="Empresa Seção", active_plan_status="ACTIVE")
    rascunho = PoliticaIA.objects.create(tenant=tenant, versao=1)
    settings.SANDBOX_PROVIDER = "docker"

    with pytest.raises(ValueError, match="microvm"):
        _aplicar_secao(rascunho, "isolamento", QueryDict("micro_vm_obrigatorio=1"))

    assert rascunho.micro_vm_obrigatorio is False
    assert rascunho.execucao_isolada is False


@pytest.mark.django_db
def test_aplicar_secao_isolamento_aceita_sem_exigencia(db, settings):
    from django.http import QueryDict

    from interface_no_code.views_ia import _aplicar_secao
    from multi_tenant.models import Tenant

    tenant = Tenant.objects.create(name="Empresa Seção Livre", active_plan_status="ACTIVE")
    rascunho = PoliticaIA.objects.create(tenant=tenant, versao=1)
    # Provedor desconhecido não importa: nada de isolamento foi exigido.
    settings.SANDBOX_PROVIDER = "provedor-inexistente"

    _aplicar_secao(rascunho, "isolamento", QueryDict("rede_externa_permitida=1"))

    assert rascunho.micro_vm_obrigatorio is False
    assert rascunho.execucao_isolada is False
    assert rascunho.rede_externa_permitida is True
