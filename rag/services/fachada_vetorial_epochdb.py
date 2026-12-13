# TRACE: 008-alta-coesao-baixo-acoplamento | Adaptador EpochDB do contrato ''BaseVetorial'' (T023/D-09). | sha256:113437ed
"""Adaptador EpochDB do contrato ``BaseVetorial`` (backend único desde T051).

Liga a fachada da feature 009 aos consumidores do RAG (``pipeline``,
``recuperador``, ``amostragem``): grava e busca nos mesmos namespaces do
``resolver_fontes_recuperacao` — ``empresa``, ``departamento:<id>`` e
``agente:<id>`` — para que a união de camadas e o ``RecuperadorRagEpochDB``
(sessão + fontes compartilhadas) continuem isolados por tenant, agente e
sessão. É o único backend desde a FASE 5 (sem flag, sem seletor).

Semântica do contrato ``BaseVetorial``:

- ``inserir_chunks`` devolve os ``chroma_id`` dos chunks (o id do EpochDB
  fica no metadado) e os vetores são recalculados pelo embedder proxy — o
  EpochDB só aceita texto, não vetor pronto;
- metadados carregam ``escopo`` (consumidor legado) **e** ``tipo_escopo``
  (filtro do ``resolver_fontes_recuperacao``), além de ``chroma_id`` para
  preservar a identidade que os consumidores já usam;
- resultados não trazem ``score``: o EpochDB ranqueia sem pontuação
  pública comparável, e o corte por threshold em ``rag.recuperador``
  trata ausência de score como "sem score" e mantém o item;
- listagem e apagação usam ``TEXTO_LISTAGEM`` como consulta-sentinela (o
  endpoint interno de embeddings recusa texto vazio) com teto em
  ``LIMITE_LISTAGEM``.
"""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings

from rag import config, embeddings
from rag.services.backend_epochdb import (
    RepositorioRagEpochDB,
    criar_backend_epochdb,
)
from rag.services.embedder_proxy import url_embed_interno

logger = logging.getLogger(__name__)

#: Consulta-sentinela de listagem: o embedder interno recusa texto vazio.
TEXTO_LISTAGEM = " "

#: Teto de memórias por chamada de listagem/apagação (o EpochDB não pagina).
LIMITE_LISTAGEM = 10_000

#: Limite máximo de resultados por busca (MAX_QUERY_K do EpochDB 1.14.x).
MAX_QUERY_K = 50

#: Escopos de ``RagChunk.ESCOPOS`` — os únicos com namespace derivável.
ESCOPOS = frozenset({"empresa", "departamento", "agente"})

_repositorios: dict[tuple[str, str], RepositorioRagEpochDB] = {}


def _namespace_de_escopo(
    escopo: str,
    department_id: str | None,
    agent_template_id: str | None,
) -> str:
    """Deriva o namespace EpochDB de um escopo legado.

    Args:
        escopo: ``empresa``, ``departamento`` ou ``agente``.
        department_id: dono da camada de departamento (obrigatório nela).
        agent_template_id: dono da camada de agente (obrigatório nela).

    Returns:
        Namespace no mesmo formato do ``resolver_fontes_recuperacao``.

    Raises:
        ValueError: escopo desconhecido ou sem o identificador dono.
    """
    if escopo == "empresa":
        return "empresa"
    if escopo == "departamento":
        if not department_id:
            raise ValueError("A camada de departamento exige department_id")
        return f"departamento:{department_id}"
    if escopo == "agente":
        if not agent_template_id:
            raise ValueError("A camada de agente exige agent_template_id")
        return f"agente:{agent_template_id}"
    raise ValueError(f"Escopo de RAG desconhecido: {escopo!r} (aceitos: {sorted(ESCOPOS)})")


def _filtros_de_camada(camada: dict) -> dict[str, Any]:
    """Filtros de metadado de uma camada (só os identificadores presentes)."""
    filtros: dict[str, Any] = {"escopo": camada["tipo"]}
    if camada.get("department_id"):
        filtros["department_id"] = str(camada["department_id"])
    if camada.get("agent_template_id"):
        filtros["agent_template_id"] = str(camada["agent_template_id"])
    return filtros


def _tenant(tenant_id: str):
    """Resolve a instância ``Tenant`` para o modelo de embeddings do tenant."""
    from multi_tenant.models import Tenant

    return Tenant.objects.filter(id=tenant_id).first()


def repositorio(tenant_id: str, namespace: str) -> RepositorioRagEpochDB:
    """Repositório cacheado por (tenant, namespace) — fábrica do recuperador.

    Args:
        tenant_id: dono do dado (também define o modelo de embeddings).
        namespace: namespace EpochDB (``empresa``, ``departamento:<id>``,
            ``agente:<id>``, ``sessao:<ag>:<sessao>``).

    Returns:
        Repositório compartilhado pelo processo (``RecuperadorRagEpochDB``
        recebe essa função como ``fabrica_repositorio``).
    """
    chave = (str(tenant_id), str(namespace))
    repo = _repositorios.get(chave)
    if repo is None:
        url_embed = url_embed_interno(str(getattr(settings, "RAG_EMBED_URL", "") or ""))
        if not url_embed:
            raise ValueError(
                "RAG_EMBED_URL vazio: a fachada EpochDB pede embeddings pela view "
                "interna do app (ex.: http://127.0.0.1:8000) — configure a variável"
            )
        modelo, _provedor = embeddings.resolver_modelo_embed(_tenant(str(tenant_id)))
        repo = criar_backend_epochdb(
            tenant_id=str(tenant_id),
            namespace=str(namespace),
            modelo_embedding=modelo,
            dimensao=config.DIMENSAO_VETORIAL,
            fingerprint=config.fingerprint_indice(modelo, config.DIMENSAO_VETORIAL),
            url_embedder=url_embed,
            token_embedder=str(getattr(settings, "RAG_EMBED_TOKEN", "") or ""),
        )
        _repositorios[chave] = repo
    return repo


def limpar_cache() -> None:
    """Fecha e esvazia os repositórios cacheados (testes e troca de settings)."""
    for repo in list(_repositorios.values()):
        try:
            repo.fechar()
        except Exception:  # noqa: BLE001 — fechar índice não pode derrubar o fluxo
            logger.warning("Falha ao fechar repositório EpochDB", exc_info=True)
    _repositorios.clear()


def _normalizar(memoria: Any) -> dict:
    """Converte uma memória do EpochDB no item do contrato legado (sem score)."""
    metadados = dict(memoria.metadata or {})
    return {
        "chroma_id": str(metadados.get("chroma_id") or memoria.id),
        "texto": str(memoria.text),
        "source": str(metadados.get("source") or ""),
        "documento": str(metadados.get("documento") or metadados.get("document_name") or ""),
        "pagina": metadados.get("pagina"),
        "secao": str(metadados.get("secao") or ""),
        "trecho_inicio": metadados.get("trecho_inicio"),
        "trecho_fim": metadados.get("trecho_fim"),
        "escopo": str(metadados.get("escopo") or ""),
        "agent_template_id": metadados.get("agent_template_id") or None,
    }


def _metadados_de_chunk(
    chunk: dict,
    *,
    department_id: str | None,
    escopo: str,
    agent_template_id: str | None,
) -> dict[str, Any]:
    """Monta os metadados de um chunk no formato legado + filtros do EpochDB."""
    metadados: dict[str, Any] = {
        "chroma_id": str(chunk["chroma_id"]),
        "escopo": escopo,
        "tipo_escopo": escopo,
        "source": chunk.get("source_reference", ""),
        "document_name": chunk.get("document_name", ""),
        "titulo": chunk.get("titulo", ""),
        "autor": chunk.get("autor", ""),
        "fonte": chunk.get("fonte", ""),
        "idioma": chunk.get("idioma", ""),
        "tags": chunk.get("tags", ""),
    }
    if escopo in ("departamento", "agente") and department_id:
        metadados["department_id"] = str(department_id)
    if escopo == "agente" and agent_template_id:
        metadados["agent_template_id"] = str(agent_template_id)
    return metadados


def _listar(
    repo: RepositorioRagEpochDB,
    *,
    tenant_id: str,
    namespace: str,
    filtros: dict[str, Any],
    limite: int = LIMITE_LISTAGEM,
) -> list[Any]:
    """Lista memórias do namespace com o texto-sentinela (sem paginação).

    ``min_score=-1.0`` desliga o corte do SDK: a consulta-sentinela não
    representa a busca do usuário e o objetivo é varrer a camada inteira
    (o SDK descartaria vetores com score negativo).
    """
    memorias = repo.buscar(TEXTO_LISTAGEM, limite=limite, filtros=filtros, min_score=-1.0)
    if len(memorias) >= limite:
        logger.warning(
            "Listagem EpochDB no teto de %s memórias | tenant=%s namespace=%s",
            limite,
            tenant_id,
            namespace,
        )
    return memorias


def inserir_chunks(
    *,
    tenant_id: str,
    department_id: str | None = None,
    escopo: str = "departamento",
    agent_template_id: str | None = None,
    chunks: list[dict],
    tenant=None,
) -> list[str]:
    """Grava chunks na camada do EpochDB (vetor recalculado pelo proxy).

    Args:
        tenant_id: dono do dado.
        department_id: departamento dono da camada.
        escopo: ``empresa``, ``departamento`` ou ``agente``.
        agent_template_id: agente dono da camada.
        chunks: dicts com ``chroma_id``, ``texto`` e proveniência do doc.
        tenant: instância do tenant (o adaptador resolve o modelo pelo id;
            mantido por compatibilidade de assinatura com o legado).

    Returns:
        Os ``chroma_id`` gravados, na ordem informada.

    Raises:
        ValueError: escopo desconhecido/sem dono ou chunk sem ``chroma_id``.
    """
    if not chunks:
        return []
    namespace = _namespace_de_escopo(escopo, department_id, agent_template_id)
    repo = repositorio(tenant_id, namespace)
    repo.guardar_lote(
        {
            "texto": chunk["texto"],
            "metadados": _metadados_de_chunk(
                chunk,
                department_id=department_id,
                escopo=escopo,
                agent_template_id=agent_template_id,
            ),
        }
        for chunk in chunks
    )
    return [str(chunk["chroma_id"]) for chunk in chunks]


def consultar_vetores(
    *,
    tenant_id: str,
    department_id: str,
    consulta: str,
    top_k: int = 20,
) -> list[dict]:
    """Busca top-k na camada de departamento (isolada por tenant/namespace)."""
    if not consulta.strip():
        return []
    namespace = _namespace_de_escopo("departamento", department_id, None)
    repo = repositorio(tenant_id, namespace)
    memorias = repo.buscar(
        consulta,
        limite=min(top_k, MAX_QUERY_K),
        filtros={"escopo": "departamento", "department_id": str(department_id)},
    )
    return [_normalizar(memoria) for memoria in memorias]


def consultar_vetores_escopos(
    *,
    tenant_id: str,
    consulta: str,
    top_k: int = 20,
    camadas: list[dict] | None = None,
) -> list[dict]:
    """Busca top-k em união de camadas, deduplicando por ``chroma_id``."""
    if not consulta.strip():
        return []
    ativas = list(camadas) if camadas else [{"tipo": "empresa"}]
    itens: list[dict] = []
    vistos: set[str] = set()
    limite_por_camada = min(top_k, MAX_QUERY_K)
    for camada in ativas:
        namespace = _namespace_de_escopo(
            camada["tipo"],
            camada.get("department_id"),
            camada.get("agent_template_id"),
        )
        repo = repositorio(tenant_id, namespace)
        memorias = repo.buscar(
            consulta, limite=limite_por_camada, filtros=_filtros_de_camada(camada)
        )
        for memoria in memorias:
            item = _normalizar(memoria)
            if item["chroma_id"] in vistos:
                continue
            vistos.add(item["chroma_id"])
            itens.append(item)
            if len(itens) >= top_k:
                return itens
    return itens


def apagar_por_documento(
    *,
    tenant_id: str,
    escopo: str,
    document_name: str,
    department_id: str | None = None,
    agent_template_id: str | None = None,
    excluir_chroma_ids: list[str] | None = None,
) -> int:
    """Remove do índice os chunks de UM documento da camada (issue #22).

    A apagação é por ``document_name`` (metadado indexado em todo chunk):
    indexar um documento novo não destrói os demais da mesma camada —
    comportamento anterior, que apagava a camada inteira e deixava o
    Postgres marcando todos os documentos como ``INDEXED``.

    Quando ``excluir_chroma_ids`` é informado, os chunks cujos ``chroma_id``
    estejam na lista são preservados (usado na re-indexação para não apagar
    os chunks que acabaram de ser inseridos, garantindo atomicidade: se a
    inserção falhar, os antigos permanecem intactos).
    """
    if not document_name:
        raise ValueError("document_name é obrigatório para apagar por documento")
    namespace = _namespace_de_escopo(escopo, department_id, agent_template_id)
    repo = repositorio(tenant_id, namespace)
    filtros = _filtros_de_camada(
        {
            "tipo": escopo,
            "department_id": department_id,
            "agent_template_id": agent_template_id,
        }
    )
    filtros["document_name"] = document_name
    excluidos = set(excluir_chroma_ids or [])
    apagados = 0
    falhas = 0
    for memoria in _listar(repo, tenant_id=tenant_id, namespace=namespace, filtros=filtros):
        chroma_id = str((memoria.metadata or {}).get("chroma_id") or memoria.id)
        if chroma_id in excluidos:
            continue
        try:
            repo.apagar(str(memoria.id))
            apagados += 1
        except Exception as exc:  # noqa: BLE001 — nao parar a apagacao por um chunk
            falhas += 1
            logger.warning(
                "apagar_por_documento: falha ao apagar chunk | "
                "tenant=%s escopo=%s document_name=%s chroma_id=%s erro=%s",
                tenant_id,
                escopo,
                document_name,
                chroma_id,
                exc,
            )
    if apagados == 0 and falhas == 0:
        logger.warning(
            "apagar_por_documento: nenhum chunk encontrado para apagar | "
            "tenant=%s escopo=%s document_name=%s department_id=%s agent_template_id=%s",
            tenant_id,
            escopo,
            document_name,
            department_id,
            agent_template_id,
        )
    return apagados


def apagar_por_escopo(
    *,
    tenant_id: str,
    escopo: str,
    department_id: str | None = None,
    agent_template_id: str | None = None,
) -> int:
    """Remove as memórias de uma camada e devolve quantas saíram.

    Diferente do legado (``DELETE`` por cláusula), a apagação lista as
    memórias do namespace com o texto-sentinela e remove uma a uma — teto
    em ``LIMITE_LISTAGEM`` por chamada.
    """
    namespace = _namespace_de_escopo(escopo, department_id, agent_template_id)
    repo = repositorio(tenant_id, namespace)
    filtros = _filtros_de_camada(
        {
            "tipo": escopo,
            "department_id": department_id,
            "agent_template_id": agent_template_id,
        }
    )
    apagados = 0
    for memoria in _listar(repo, tenant_id=tenant_id, namespace=namespace, filtros=filtros):
        repo.apagar(str(memoria.id))
        apagados += 1
    return apagados


def apagar_por_departamento(*, tenant_id: str, department_id: str) -> int:
    """Remove a camada de departamento (semântica do legado)."""
    return apagar_por_escopo(
        tenant_id=tenant_id, escopo="departamento", department_id=department_id
    )


def listar_chunks_departamento(*, tenant_id: str, department_id: str) -> list[dict]:
    """Lista os chunks da camada de departamento (amostragem/schema)."""
    if not department_id:
        return []
    namespace = _namespace_de_escopo("departamento", department_id, None)
    repo = repositorio(tenant_id, namespace)
    filtros = {"escopo": "departamento", "department_id": str(department_id)}
    return [
        {
            "chroma_id": str(memoria.metadata or {}).get("chroma_id") or str(memoria.id),
            "texto": str(memoria.text),
            "source": str((memoria.metadata or {}).get("source") or ""),
        }
        for memoria in _listar(repo, tenant_id=tenant_id, namespace=namespace, filtros=filtros)
    ]


def obter_cliente():
    """Sem conexão compartilhada: cada (tenant, namespace) tem seu repositório."""
    return None


def obter_colecao():
    """Nome lógico do índice — o EpochDB isola por tenant e namespace."""
    return "epochdb"
