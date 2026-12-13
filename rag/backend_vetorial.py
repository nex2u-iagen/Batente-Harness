# TRACE: 008-alta-coesao-baixo-acoplamento | Seletor de backend vetorial (item 5 da auditoria 2.0). | sha256:dd64b7b1
"""Fachada pública do backend vetorial (T051, feature 009).

O EpochDB é o único backend do RAG: este módulo delega tudo à fachada
``rag.services.fachada_vetorial_epochdb`` com os mesmos nomes que os
consumidores (``pipeline``, ``recuperador``, ``amostragem``) já usam.
As flags transitórias ``RAG_BACKEND``/``RAG_BACKEND_VETORIAL`` (D-09)
foram removidas na FASE 5 — sem seletor, sem rollback por env.

A superfície comum fica no Protocol ``BaseVetorial``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rag.services import fachada_vetorial_epochdb as _fachada

#: Funções que o backend precisa expor (contrato validado em teste).
MEMBROS: tuple[str, ...] = (
    "inserir_chunks",
    "consultar_vetores",
    "consultar_vetores_escopos",
    "apagar_por_escopo",
    "apagar_por_documento",
    "apagar_por_departamento",
    "listar_chunks_departamento",
    "obter_cliente",
    "obter_colecao",
)


@runtime_checkable
class BaseVetorial(Protocol):
    """Contrato comum do backend vetorial do RAG (implementado pela fachada)."""

    def inserir_chunks(*args, **kwargs) -> list[str]: ...
    def consultar_vetores(*args, **kwargs) -> list[dict]: ...
    def consultar_vetores_escopos(*args, **kwargs) -> list[dict]: ...
    def apagar_por_escopo(*args, **kwargs) -> int: ...
    def apagar_por_documento(*args, **kwargs) -> int: ...
    def apagar_por_departamento(*args, **kwargs) -> int: ...
    def listar_chunks_departamento(*args, **kwargs) -> list[dict]: ...
    def obter_cliente(*args, **kwargs): ...
    def obter_colecao(*args, **kwargs): ...


def obter_backend() -> BaseVetorial:
    """Retorna a fachada EpochDB (único backend; sem seletor desde T051)."""
    faltantes = [m for m in MEMBROS if not callable(getattr(_fachada, m, None))]
    if faltantes:
        raise TypeError(f"Fachada EpochDB não implementa BaseVetorial: faltam {faltantes}")
    return _fachada


def inserir_chunks(
    *,
    tenant_id: str,
    department_id: str | None = None,
    escopo: str = "departamento",
    agent_template_id: str | None = None,
    chunks: list[dict],
    tenant=None,
) -> list[str]:
    """Insere chunks no EpochDB (ver ``BaseVetorial.inserir_chunks``)."""
    return _fachada.inserir_chunks(
        tenant_id=tenant_id,
        department_id=department_id,
        escopo=escopo,
        agent_template_id=agent_template_id,
        chunks=chunks,
        tenant=tenant,
    )


def consultar_vetores(
    *,
    tenant_id: str,
    department_id: str,
    consulta: str,
    top_k: int = 20,
) -> list[dict]:
    """Busca top-k por departamento no EpochDB."""
    return _fachada.consultar_vetores(
        tenant_id=tenant_id,
        department_id=department_id,
        consulta=consulta,
        top_k=top_k,
    )


def consultar_vetores_escopos(
    *,
    tenant_id: str,
    consulta: str,
    top_k: int = 20,
    camadas: list[dict] | None = None,
) -> list[dict]:
    """Busca top-k em união de camadas no EpochDB."""
    return _fachada.consultar_vetores_escopos(
        tenant_id=tenant_id,
        consulta=consulta,
        top_k=top_k,
        camadas=camadas,
    )


def apagar_por_escopo(
    *,
    tenant_id: str,
    escopo: str,
    department_id: str | None = None,
    agent_template_id: str | None = None,
) -> int:
    """Apaga chunks de uma camada no EpochDB."""
    return _fachada.apagar_por_escopo(
        tenant_id=tenant_id,
        escopo=escopo,
        department_id=department_id,
        agent_template_id=agent_template_id,
    )


def apagar_por_documento(
    *,
    tenant_id: str,
    escopo: str,
    document_name: str,
    department_id: str | None = None,
    agent_template_id: str | None = None,
    excluir_chroma_ids: list[str] | None = None,
) -> int:
    """Apaga os chunks de um documento no índice (sem tocar nos demais).

    Quando ``excluir_chroma_ids`` é informado, os chunks cujos ``chroma_id``
    estejam na lista são preservados (garantia de atomicidade na re-indexação).
    """
    return _fachada.apagar_por_documento(
        tenant_id=tenant_id,
        escopo=escopo,
        document_name=document_name,
        department_id=department_id,
        agent_template_id=agent_template_id,
        excluir_chroma_ids=excluir_chroma_ids,
    )


def apagar_por_departamento(*, tenant_id: str, department_id: str) -> int:
    """Apaga a camada de departamento no EpochDB."""
    return _fachada.apagar_por_departamento(tenant_id=tenant_id, department_id=department_id)


def listar_chunks_departamento(*, tenant_id: str, department_id: str) -> list[dict]:
    """Lista chunks do departamento (amostragem/schema) no EpochDB."""
    return _fachada.listar_chunks_departamento(tenant_id=tenant_id, department_id=department_id)


def obter_cliente():
    """Cliente do EpochDB (uso avançado; prefira as facades)."""
    return _fachada.obter_cliente()


def obter_colecao():
    """Namespace/índice lógico do EpochDB (uso avançado; prefira as facades)."""
    return _fachada.obter_colecao()
