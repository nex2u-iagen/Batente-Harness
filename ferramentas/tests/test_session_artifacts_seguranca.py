# TRACE: 008-alta-coesao-baixo-acoplamento | Avaliação de segurança: registro de artefatos de sessão na sandbox. | sha256:42074f7c
"""Avaliação de segurança: registro de artefatos de sessão na sandbox.

Cobre: registro apenas para escrita bem-sucedida, somente dentro da sandbox
do tenant, dedupe, ignorar saída sem sessão/tenant, e não registrar em erro.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from django.contrib.auth.models import User

from agente_runtime.models import AgentSession, AgentTemplate, SessionArtifact
from ferramentas.caminhos import com_caminhos, raiz_sandbox
from multi_tenant.models import Department, Employee, GovernanceLevel, Tenant


@pytest.fixture
def escopo(db):
    tenant = Tenant.objects.create(name="T-Sec", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="D")
    gov = GovernanceLevel.objects.create(
        tenant=tenant, name="G", pode_criar_agentes=True
    )
    user = User.objects.create_user(username="u_sec_art", password="x")
    emp = Employee.objects.create(user=user, department=dept, governance_level=gov)
    tpl = AgentTemplate.objects.create(department=dept, name="A")
    sess = AgentSession.objects.create(agent_template=tpl, employee=emp, max_turns=15)
    ctx = {
        "tenant_id": str(tenant.id),
        "department_id": str(dept.id),
        "session_id": str(sess.id),
        "employee_id": str(emp.id),
    }
    yield {"tenant": tenant, "dept": dept, "sess": sess, "ctx": ctx}
    shutil.rmtree(raiz_sandbox(str(tenant.id)), ignore_errors=True)


@pytest.mark.django_db
def test_escrita_sucesso_registra_artefato_na_sandbox(escopo):
    @com_caminhos("caminho", escrita=True)
    def gerar(caminho, ctx=None):
        Path(caminho).write_text("ok", encoding="utf-8")
        return {"status": "ok", "caminho": caminho}

    out = gerar("relatorio.txt", ctx=escopo["ctx"])
    assert out["status"] == "ok"

    arts = list(SessionArtifact.objects.filter(session=escopo["sess"]))
    assert len(arts) == 1
    art = arts[0]
    assert art.nome_arquivo == "relatorio.txt"
    assert art.tenant_id == escopo["tenant"].id
    assert art.session_id == escopo["sess"].id
    raiz = raiz_sandbox(str(escopo["tenant"].id)).resolve()
    assert Path(art.caminho_absoluto).resolve().is_relative_to(raiz)


@pytest.mark.django_db
def test_erro_da_tool_nao_registra_artefato(escopo):
    @com_caminhos("caminho", escrita=True)
    def falhar(caminho, ctx=None):
        Path(caminho).write_text("parcial", encoding="utf-8")
        return {"erro": "falhou"}

    out = falhar("x.txt", ctx=escopo["ctx"])
    assert out["erro"] == "falhou"
    assert SessionArtifact.objects.filter(session=escopo["sess"]).count() == 0


@pytest.mark.django_db
def test_escrita_param_saida_registra_somente_saida(escopo):
    @com_caminhos("entrada", "saida", escrita=("saida",))
    def converter(entrada, saida, ctx=None):
        Path(entrada).write_text("in", encoding="utf-8")
        Path(saida).write_text("out", encoding="utf-8")
        return {"status": "ok"}

    raiz = raiz_sandbox(str(escopo["tenant"].id), str(escopo["dept"].id)).resolve()
    entrada = str(raiz / "in.txt")
    saida = str(raiz / "out.txt")
    converter(entrada, saida, ctx=escopo["ctx"])

    nomes = set(
        SessionArtifact.objects.filter(session=escopo["sess"]).values_list(
            "nome_arquivo", flat=True
        )
    )
    assert nomes == {"out.txt"}


@pytest.mark.django_db
def test_sem_contexto_sessao_nao_registra(escopo):
    @com_caminhos("caminho", escrita=True)
    def gerar(caminho, ctx=None):
        Path(caminho).write_text("ok", encoding="utf-8")
        return {"status": "ok"}

    gerar(
        "sem_ctx.txt",
        ctx={
            "tenant_id": str(escopo["tenant"].id),
            "department_id": str(escopo["dept"].id),
        },
    )
    assert SessionArtifact.objects.count() == 0


@pytest.mark.django_db
def test_nao_registra_caminho_fora_da_sandbox(escopo, tmp_path):
    fora = tmp_path / "fora.txt"

    @com_caminhos("caminho", escrita=True)
    def gerar(caminho, ctx=None):
        Path(caminho).write_text("ok", encoding="utf-8")
        return {"status": "ok", "arquivo": str(fora)}

    # O decorator bloqueia caminho fora da sandbox antes de executar
    out = gerar(str(fora), ctx=escopo["ctx"])
    assert "erro" in out
    assert SessionArtifact.objects.filter(session=escopo["sess"]).count() == 0


@pytest.mark.django_db
def test_dedupe_mesmo_arquivo_mesma_sessao(escopo):
    @com_caminhos("caminho", escrita=True)
    def gerar(caminho, ctx=None):
        Path(caminho).write_text("ok", encoding="utf-8")
        return {"status": "ok"}

    gerar("dup.txt", ctx=escopo["ctx"])
    gerar("dup.txt", ctx=escopo["ctx"])
    assert (
        SessionArtifact.objects.filter(
            session=escopo["sess"], nome_arquivo="dup.txt"
        ).count()
        == 1
    )
