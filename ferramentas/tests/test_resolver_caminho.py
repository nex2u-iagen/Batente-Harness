# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de resolver_caminho contra RaizAutorizada: caminho válido, traversal, symlink, isolamento. | sha256:ce78c5e1
"""Testes de resolver_caminho contra RaizAutorizada: caminho válido, traversal, symlink, isolamento."""

import uuid
from pathlib import Path

import pytest
from django.contrib.auth.models import User

from ferramentas.models import RaizAutorizada
from multi_tenant.models import Tenant


@pytest.fixture(autouse=True)
def _sandbox_isolada(tmp_path_factory, settings):
    """Sandbox do tenant em tmp_path: os testes não dependem de data/sandbox.

    Fica num diretório *irmão* de ``tmp_path`` para que "caiu na sandbox" e
    "caiu na raiz autorizada do outro tenant" sejam verificáveis por caminho.
    """
    settings.SANDBOX_BASE = tmp_path_factory.mktemp("sandbox")


def _criar_raiz(tmp_path, tenant_id, modo="leitura_escrita", ativo=True, caminho=None):
    Tenant.objects.get_or_create(
        id=tenant_id,
        defaults={"name": f"Tenant {str(tenant_id)[:8]}", "active_plan_status": "ACTIVE"},
    )
    return RaizAutorizada.objects.create(
        tenant_id=tenant_id,
        caminho_absoluto=str(caminho or tmp_path),
        modo=modo,
        ativo=ativo,
        criado_por=User.objects.create_user(username=f"user_{str(tenant_id)[:8]}", password="x"),
    )


@pytest.mark.django_db
def test_resolver_caminho_valido(tmp_path):
    """Caminho relativo dentro da raiz autorizada deve ser resolvido."""
    raiz = _criar_raiz(tmp_path, uuid.uuid4())
    from ferramentas.caminhos import resolver_caminho

    alvo = resolver_caminho("arquivo.txt", {"tenant_id": str(raiz.tenant_id)})
    assert alvo == tmp_path / "arquivo.txt"
    assert alvo.is_relative_to(tmp_path)


@pytest.mark.django_db
def test_resolver_caminho_traversal_bloqueado(tmp_path):
    """Caminho com ../ deve ser bloqueado (CaminhoBloqueado)."""
    raiz = _criar_raiz(tmp_path, uuid.uuid4())
    from ferramentas.caminhos import CaminhoBloqueado, resolver_caminho

    with pytest.raises(CaminhoBloqueado):
        resolver_caminho("../../etc/passwd", {"tenant_id": str(raiz.tenant_id)})


@pytest.mark.django_db
def test_resolver_caminho_caminho_absoluto_fora_da_raiz_bloqueado(tmp_path):
    """Caminho absoluto fora da raiz deve ser bloqueado."""
    raiz = _criar_raiz(tmp_path, uuid.uuid4())
    from ferramentas.caminhos import CaminhoBloqueado, resolver_caminho

    with pytest.raises(CaminhoBloqueado):
        resolver_caminho("/etc/passwd", {"tenant_id": str(raiz.tenant_id)})


@pytest.mark.django_db
def test_resolver_caminho_isolamento_multi_tenant(tmp_path):
    """Tenant B não alcança a raiz autorizada do tenant A."""
    raiz_a = _criar_raiz(tmp_path, uuid.uuid4())
    # Tenant B sem raiz autorizada: a resolução fica na sandbox dele.
    tenant_b = Tenant.objects.create(name="Tenant B sem raiz", active_plan_status="ACTIVE")
    from ferramentas.caminhos import raiz_sandbox, resolver_caminho

    resolvido = resolver_caminho("arquivo.txt", {"tenant_id": str(tenant_b.id)})

    assert not resolvido.is_relative_to(Path(raiz_a.caminho_absoluto))
    assert resolvido.is_relative_to(raiz_sandbox(tenant_b.id).resolve())
    assert not RaizAutorizada.objects.filter(tenant_id=tenant_b.id, ativo=True).exists()


@pytest.mark.django_db
def test_resolver_caminho_raiz_inativa_nao_autoriza(tmp_path):
    """Raiz inativa não autoriza: a resolução cai na sandbox do tenant."""
    raiz = _criar_raiz(tmp_path, uuid.uuid4(), ativo=False)
    from ferramentas.caminhos import raiz_sandbox, resolver_caminho

    resolvido = resolver_caminho("arquivo.txt", {"tenant_id": str(raiz.tenant_id)})

    assert not resolvido.is_relative_to(Path(raiz.caminho_absoluto))
    assert resolvido.is_relative_to(raiz_sandbox(raiz.tenant_id).resolve())


@pytest.mark.django_db
def test_resolver_caminho_symlink_raiz_bloqueado(tmp_path):
    """Raiz autorizada configurada como symlink é recusada (fail closed)."""
    alvo_fora = tmp_path / "fora"
    alvo_fora.mkdir(exist_ok=True)
    symlink_raiz = tmp_path / "link_raiz"
    symlink_raiz.symlink_to(alvo_fora)

    # A raiz registrada no banco É o symlink; resolvê-lo esconderia o alvo.
    raiz = _criar_raiz(tmp_path, uuid.uuid4(), caminho=symlink_raiz)

    from ferramentas.caminhos import CaminhoBloqueado, resolver_caminho

    with pytest.raises(CaminhoBloqueado):
        resolver_caminho("qualquer_coisa", {"tenant_id": str(raiz.tenant_id)})
