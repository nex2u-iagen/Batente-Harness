# TRACE: 008-alta-coesao-baixo-acoplamento | Avaliação de segurança: download de artefatos de sessão. | sha256:79e73ce0
"""Avaliação de segurança: download de artefatos de sessão.

Valida autenticação, escopo tenant/sessão, e bloqueio de path fora da sandbox.
"""

from __future__ import annotations

import shutil

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from agente_runtime.models import AgentSession, AgentTemplate, SessionArtifact
from ferramentas.caminhos import raiz_sandbox
from multi_tenant.models import Department, Employee, GovernanceLevel, Tenant


@pytest.fixture(autouse=True)
def _sandbox_isolada(tmp_path, settings):
    """Isola os artefatos em tmp_path, sem depender de data/sandbox no host."""
    settings.SANDBOX_BASE = tmp_path / "sandbox"


@pytest.fixture
def cenario(db):
    tenant = Tenant.objects.create(name="T-DL", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="D")
    gov = GovernanceLevel.objects.create(tenant=tenant, name="G")
    user = User.objects.create_user(username="u_dl", password="senha-forte-123")
    emp = Employee.objects.create(user=user, department=dept, governance_level=gov)
    tpl = AgentTemplate.objects.create(department=dept, name="A")
    sess = AgentSession.objects.create(agent_template=tpl, employee=emp, max_turns=15)

    raiz = raiz_sandbox(str(tenant.id), str(dept.id)).resolve()
    raiz.mkdir(parents=True, exist_ok=True)
    arquivo = raiz / "relatorio.txt"
    arquivo.write_text("conteudo-seguro", encoding="utf-8")
    art = SessionArtifact.objects.create(
        session=sess,
        tenant=tenant,
        employee=emp,
        nome_arquivo="relatorio.txt",
        caminho_absoluto=str(arquivo),
        mime_type="text/plain",
        tamanho_bytes=arquivo.stat().st_size,
        tool_nome="gerar_txt",
    )
    yield {
        "tenant": tenant,
        "dept": dept,
        "user": user,
        "emp": emp,
        "sess": sess,
        "art": art,
        "arquivo": arquivo,
    }
    shutil.rmtree(raiz_sandbox(str(tenant.id)), ignore_errors=True)


def _url(sess, art):
    return reverse(
        "interface_no_code:download_artefato_sessao",
        kwargs={"session_id": sess.id, "artifact_id": art.id},
    )


@pytest.mark.django_db
def test_download_autenticado_e_no_escopo(client, cenario):
    client.force_login(cenario["user"])
    # Simula tenant no request como middleware faz
    session = client.session
    session["tenant_id"] = str(cenario["tenant"].id)
    session.save()
    resp = client.get(_url(cenario["sess"], cenario["art"]))
    # Pode ser 200 ou redirect dependendo de middleware; aceitamos 200 como sucesso
    assert resp.status_code == 200
    assert (
        b"conteudo-seguro" in b"".join(resp.streaming_content) if resp.streaming else resp.content
    )
    assert "attachment" in resp.get("Content-Disposition", "")


@pytest.mark.django_db
def test_download_anonimo_negado(client, cenario):
    resp = client.get(_url(cenario["sess"], cenario["art"]))
    assert resp.status_code in (302, 403)


@pytest.mark.django_db
def test_download_arquivo_fora_da_sandbox_negado(client, cenario, tmp_path):
    fora = tmp_path / "segredo.txt"
    fora.write_text("segredo", encoding="utf-8")
    art = SessionArtifact.objects.create(
        session=cenario["sess"],
        tenant=cenario["tenant"],
        employee=cenario["emp"],
        nome_arquivo="segredo.txt",
        caminho_absoluto=str(fora.resolve()),
        mime_type="text/plain",
        tamanho_bytes=7,
        tool_nome="x",
    )
    client.force_login(cenario["user"])
    session = client.session
    session["tenant_id"] = str(cenario["tenant"].id)
    session.save()
    resp = client.get(_url(cenario["sess"], art))
    assert resp.status_code == 403


@pytest.mark.django_db
def test_download_tenant_alheio_negado(client, cenario):
    outro = Tenant.objects.create(name="T2", active_plan_status="ACTIVE")
    dept2 = Department.objects.create(tenant=outro, name="D2")
    gov2 = GovernanceLevel.objects.create(tenant=outro, name="G2")
    user2 = User.objects.create_user(username="u_dl2", password="senha-forte-123")
    Employee.objects.create(user=user2, department=dept2, governance_level=gov2)

    client.force_login(user2)
    session = client.session
    session["tenant_id"] = str(outro.id)
    session.save()
    resp = client.get(_url(cenario["sess"], cenario["art"]))
    assert resp.status_code in (403, 404)
