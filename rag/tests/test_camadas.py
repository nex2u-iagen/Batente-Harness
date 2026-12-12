# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do RAG em camadas (empresa/departamento/agente) e da união de escopos. | sha256:e6e1c729
"""Testes do RAG em camadas (empresa/departamento/agente) e da união de escopos.

Roda sobre a fachada EpochDB embarcada (``tmp_path``) com embedder falso
de similaridade léxica: sem rede, sem modelo, sem pgvector e sem Neo4j.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import httpx
import pytest
from django.test import override_settings

from agente_runtime.models import AgentTemplate
from multi_tenant.models import Department, Employee, Tenant
from rag import config
from rag.backend_vetorial import consultar_vetores_escopos, inserir_chunks
from rag.models import RagDocumento
from rag.recuperador import recuperar_chunks_agente


def _vetor(texto: str) -> list[float]:
    """Vetor determinístico por palavra (textos com palavra em comum ficam próximos)."""
    dim = config.DIMENSAO_VETORIAL
    tokens = [token for token in texto.lower().split() if token] or [texto]
    soma = [0.0] * dim
    for token in tokens:
        semente = int.from_bytes(hashlib.sha256(token.encode()).digest()[:8], "big")
        for indice in range(dim):
            semente = (semente * 6364136223846793005 + 1442695040888963407) % (2**64)
            soma[indice] += (semente / 2**64) - 0.5
    norma = math.sqrt(sum(valor * valor for valor in soma)) or 1.0
    return [valor / norma for valor in soma]


@pytest.fixture
def fachada_epochdb(tmp_path, monkeypatch) -> Any:
    """Fachada embarcada com embedder falso e índice em ``tmp_path``."""
    from rag import config, embeddings
    from rag.services import fachada_vetorial_epochdb as fachada

    dim = config.DIMENSAO_VETORIAL
    modelo, _provedor = embeddings.resolver_modelo_embed(None)
    fingerprint = config.fingerprint_indice(modelo, dim)

    def responder(requisicao: httpx.Request) -> httpx.Response:
        dados = json.loads(requisicao.content)
        return httpx.Response(
            200,
            json={
                "vetores": [_vetor(texto) for texto in dados["textos"]],
                "dim": dim,
                "fingerprint": fingerprint,
            },
            request=requisicao,
        )

    cliente = httpx.Client(transport=httpx.MockTransport(responder))
    criar_real = fachada.criar_backend_epochdb

    def criar_com_falso(**kwargs: Any) -> Any:
        kwargs["cliente_http"] = cliente
        return criar_real(**kwargs)

    monkeypatch.setattr(fachada, "criar_backend_epochdb", criar_com_falso)
    with override_settings(
        EPOCHDB_URL="",
        EPOCHDB_STORAGE_DIR=str(tmp_path),
        RAG_EMBED_URL="http://app",
    ):
        try:
            yield fachada
        finally:
            fachada.limpar_cache()
    cliente.close()


@pytest.fixture
def ambiente_vetorial(monkeypatch, fachada_epochdb):
    """Cria tenant/departamento/agente; embeddings do pipeline dublados."""
    from django.contrib.auth.models import User

    tenant = Tenant.objects.create(name="Empresa Camadas", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="Comercial")
    outro = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="gestor_camadas", password="x")
    employee = Employee.objects.create(user=user, department=dept)
    agente = AgentTemplate.objects.create(
        department=dept, name="Atendente", tool_allowlist=["analise_sql"]
    )
    agente.rag_camadas = ["agente", "departamento", "empresa"]
    agente.save()

    import rag.embeddings as mod_emb

    monkeypatch.setattr(
        mod_emb, "gerar_embedding", lambda texto, *, consulta=False, tenant=None: [0.0] * 1024
    )
    monkeypatch.setattr(
        mod_emb, "gerar_embeddings", lambda textos, **kw: [[0.0] * 1024 for _ in textos]
    )

    return {"tenant": tenant, "dept": dept, "outro": outro, "employee": employee, "agente": agente}


@pytest.mark.django_db
def test_inserir_chunks_agente_grava_metadados_do_escopo(ambiente_vetorial):
    """Chunks da camada agente voltam com agent_template_id/escopo."""
    ag = ambiente_vetorial["agente"]
    dept = ambiente_vetorial["dept"]
    tid = str(ag.department.tenant_id)

    inserir_chunks(
        tenant_id=tid,
        department_id=str(dept.id),
        escopo="agente",
        agent_template_id=str(ag.id),
        chunks=[{"texto": "regra do agente", "chroma_id": "00000000-0000-0000-0000-000000000005"}],
    )

    itens = consultar_vetores_escopos(
        tenant_id=tid,
        consulta="regra do agente",
        top_k=5,
        camadas=[{"tipo": "agente", "agent_template_id": str(ag.id)}],
    )
    assert len(itens) == 1
    assert itens[0]["chroma_id"] == "00000000-0000-0000-0000-000000000005"
    assert itens[0]["escopo"] == "agente"
    assert itens[0]["agent_template_id"] == str(ag.id)


@pytest.mark.django_db
def test_union_retorna_camadas_empresa_departamento_e_agente(ambiente_vetorial):
    """A consulta em união retorna chunks das três camadas do mesmo tenant."""
    ctx = ambiente_vetorial
    tenant, dept, ag = ctx["tenant"], ctx["dept"], ctx["agente"]
    tid = str(tenant.id)
    did = str(dept.id)
    aid = str(ag.id)

    inserir_chunks(
        tenant_id=tid,
        escopo="empresa",
        chunks=[
            {
                "texto": "política geral da empresa",
                "chroma_id": "00000000-0000-0000-0000-000000000001",
            }
        ],
    )
    inserir_chunks(
        tenant_id=tid,
        department_id=did,
        escopo="departamento",
        chunks=[
            {"texto": "playbook comercial", "chroma_id": "00000000-0000-0000-0000-000000000002"}
        ],
    )
    inserir_chunks(
        tenant_id=tid,
        department_id=did,
        escopo="agente",
        agent_template_id=aid,
        chunks=[
            {
                "texto": "tom de voz do atendente",
                "chroma_id": "00000000-0000-0000-0000-000000000003",
            }
        ],
    )

    resultado = consultar_vetores_escopos(
        tenant_id=tid,
        consulta="política e playbook e tom",
        top_k=10,
        camadas=[
            {"tipo": "empresa"},
            {"tipo": "departamento", "department_id": did},
            {"tipo": "agente", "agent_template_id": aid},
        ],
    )

    ids = {r["chroma_id"] for r in resultado}
    assert ids == {
        "00000000-0000-0000-0000-000000000001",
        "00000000-0000-0000-0000-000000000002",
        "00000000-0000-0000-0000-000000000003",
    }


@pytest.mark.django_db
def test_union_isola_outro_tenant(ambiente_vetorial):
    """A união de escopos não vaza conhecimento de outro tenant."""
    ctx = ambiente_vetorial
    tenant, dept = ctx["tenant"], ctx["dept"]
    outro_tenant = Tenant.objects.create(name="Concorrente")
    outro_dept = Department.objects.create(tenant=outro_tenant, name="Ops")

    inserir_chunks(
        tenant_id=str(tenant.id),
        department_id=str(dept.id),
        chunks=[
            {"texto": "dado interno sigiloso", "chroma_id": "00000000-0000-0000-0000-000000000004"}
        ],
    )

    resultado = consultar_vetores_escopos(
        tenant_id=str(outro_tenant.id),
        consulta="dado interno",
        top_k=10,
        camadas=[{"tipo": "departamento", "department_id": str(outro_dept.id)}],
    )
    assert resultado == []


@pytest.mark.django_db
def test_recuperar_chunks_agente_respeita_camadas(ambiente_vetorial):
    """Camadas selecionadas no agente filtram a recuperação."""
    ctx = ambiente_vetorial
    tenant, dept, ag = ctx["tenant"], ctx["dept"], ctx["agente"]
    tid, did, aid = str(tenant.id), str(dept.id), str(ag.id)

    inserir_chunks(
        tenant_id=tid,
        escopo="empresa",
        chunks=[
            {
                "texto": "política geral da empresa",
                "chroma_id": "00000000-0000-0000-0000-000000000001",
            }
        ],
    )
    inserir_chunks(
        tenant_id=tid,
        department_id=did,
        escopo="agente",
        agent_template_id=aid,
        chunks=[
            {
                "texto": "conhecimento do atendente",
                "chroma_id": "00000000-0000-0000-0000-000000000002",
            }
        ],
    )

    ag.rag_camadas = ["agente"]
    ag.save()

    resultado = recuperar_chunks_agente(ag, consulta="conhecimento", top_k=10, threshold=0.0)
    ids = {r["chroma_id"] for r in resultado}
    assert ids == {"00000000-0000-0000-0000-000000000002"}

    resultado_todas = recuperar_chunks_agente(
        ag,
        consulta="missao e conhecimento",
        top_k=10,
        camadas=["agente", "empresa"],
        threshold=0.0,
    )
    assert {r["chroma_id"] for r in resultado_todas} == {
        "00000000-0000-0000-0000-000000000001",
        "00000000-0000-0000-0000-000000000002",
    }


@pytest.mark.django_db
def test_pipeline_indexa_documento_na_camada_agente(ambiente_vetorial, monkeypatch):
    """`indexar_documento` grava RagDocumento/RagChunk com escopo e agente."""
    import rag.pipeline as mod_pipeline

    monkeypatch.setattr(
        "rag.pipeline.leitura.ler_arquivo", lambda caminho: "texto do manual de atendimento" * 20
    )

    ctx = ambiente_vetorial
    doc = mod_pipeline.indexar_documento(
        ctx["dept"],
        "manual.pdf",
        escopo="agente",
        agent_template=ctx["agente"],
    )

    doc_db = RagDocumento.objects.get(pk=doc.pk)
    assert doc_db.escopo == "agente"
    assert doc_db.agent_template_id == ctx["agente"].id
    assert doc_db.department_id == ctx["dept"].id
    assert doc_db.status == "INDEXED"
    assert doc_db.rag_chunks.filter(escopo="agente").count() == doc_db.chunk_total
    assert (
        doc_db.rag_chunks.filter(agent_template_id=ctx["agente"].id).count() == doc_db.chunk_total
    )


@pytest.mark.django_db
def test_pipeline_indexa_documento_na_camada_empresa(ambiente_vetorial, monkeypatch):
    """Escopo empresa grava tenant no documento e não exige departamento."""
    import rag.pipeline as mod_pipeline

    monkeypatch.setattr(
        "rag.pipeline.leitura.ler_arquivo", lambda caminho: "política corporativa" * 15
    )

    ctx = ambiente_vetorial
    doc = mod_pipeline.indexar_documento(ctx["dept"], "politica.docx", escopo="empresa")

    doc_db = RagDocumento.objects.get(pk=doc.pk)
    assert doc_db.escopo == "empresa"
    assert doc_db.tenant_id == ctx["tenant"].id
    assert doc_db.department_id is None
    assert doc_db.rag_chunks.filter(escopo="empresa").count() == doc_db.chunk_total


@pytest.mark.django_db
def test_pipeline_reindexacao_preserva_outros_documentos_da_camada(ambiente_vetorial, monkeypatch):
    """#22: indexar um novo documento NÃO apaga os anteriores da camada.

    Antes, a "re-indexação limpa" chamava apagar_por_escopo e destruíra a
    camada inteira — o Postgres mantinha todos como INDEXED, mas o índice
    só tinha o último documento.
    """
    import rag.pipeline as mod_pipeline
    from rag.backend_vetorial import consultar_vetores

    monkeypatch.setattr(
        "rag.pipeline.leitura.ler_arquivo", lambda caminho: "conteudo do documento" * 10
    )

    ctx = ambiente_vetorial
    mod_pipeline.indexar_documento(
        ctx["dept"], "doc_um.md", escopo="agente", agent_template=ctx["agente"]
    )
    mod_pipeline.indexar_documento(
        ctx["dept"], "doc_dois.md", escopo="agente", agent_template=ctx["agente"]
    )

    # Ambos os documentos continuam na base.
    nomes = {RagDocumento.objects.get(document_name=n).status for n in ("doc_um.md", "doc_dois.md")}
    assert nomes == {"INDEXED"}

    # E ambos voltam na recuperação vetorial da camada (união de camadas).
    from rag.backend_vetorial import consultar_vetores_escopos

    recuperados = consultar_vetores_escopos(
        tenant_id=str(ctx["tenant"].id),
        consulta="conteudo do documento",
        top_k=10,
        camadas=[
            {
                "tipo": "agente",
                "department_id": str(ctx["dept"].id),
                "agent_template_id": str(ctx["agente"].id),
            }
        ],
    )
    nomes_recuperados = {r.get("document_name") or r.get("documento") for r in recuperados}
    assert nomes_recuperados >= {"doc_um.md", "doc_dois.md"}, nomes_recuperados


@pytest.mark.django_db
def test_pipeline_indexa_sem_etapa_de_grafo(ambiente_vetorial, monkeypatch, caplog):
    """T031: sem etapa Neo4j — indexação direta em INDEXED, sem config de grafo."""
    import logging

    import rag.pipeline as mod_pipeline

    monkeypatch.setattr("rag.pipeline.leitura.ler_arquivo", lambda caminho: "texto do manual" * 20)

    ctx = ambiente_vetorial

    with caplog.at_level(logging.INFO):
        doc = mod_pipeline.indexar_documento(ctx["dept"], "manual.pdf")

    doc_db = RagDocumento.objects.get(pk=doc.pk)
    assert doc_db.status == "INDEXED"
    assert not doc_db.erro
    assert "EpochDB" in caplog.text


@pytest.mark.django_db
def test_agente_sem_camadas_configuradas_nao_consulta_camada_compartilhada(monkeypatch):
    """Empresa/departamento exigem autorização explícita do agente (T022)."""
    tenant = Tenant.objects.create(name="Empresa Default Deny")
    dept = Department.objects.create(tenant=tenant, name="Juridico")
    agente = AgentTemplate.objects.create(department=dept, name="Analista")
    assert agente.rag_camadas == []

    chamadas: list[dict] = []
    monkeypatch.setattr(
        "rag.recuperador.consultar_vetores_escopos",
        lambda **kwargs: chamadas.append(kwargs) or [],
    )

    assert recuperar_chunks_agente(agente, "politica da empresa") == []
    assert chamadas == []


@pytest.mark.django_db
def test_agente_com_camada_explicita_consulta_somente_a_autorizada(monkeypatch):
    """Autorização explícita do agente mantém a camada compartilhada ativa."""
    tenant = Tenant.objects.create(name="Empresa Com Flag")
    dept = Department.objects.create(tenant=tenant, name="Juridico")
    agente = AgentTemplate.objects.create(department=dept, name="Analista")
    agente.rag_camadas = ["empresa"]
    agente.save()

    chamadas: list[dict] = []
    monkeypatch.setattr(
        "rag.recuperador.consultar_vetores_escopos",
        lambda **kwargs: chamadas.append(kwargs) or [],
    )

    recuperar_chunks_agente(agente, "politica da empresa")

    assert chamadas == [
        {
            "tenant_id": str(tenant.id),
            "consulta": "politica da empresa",
            "top_k": 20,
            "camadas": [{"tipo": "empresa"}],
        }
    ]
