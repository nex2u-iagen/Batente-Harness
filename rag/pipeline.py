# TRACE: 008-alta-coesao-baixo-acoplamento | Pipeline de indexacao do app RAG. | sha256:dc0de814
"""Pipeline de indexacao do app RAG.

Orquestra a ingestao completa de um documento: leitura -> chunks ->
embeddings -> base vetorial -> RagDocumento/RagChunk. O grafo de
conhecimento (entidades/relacoes) e indexado como triplas junto das
memorias no EpochDB (``metadata.triples``, D-08), via ``ExtratorGrafo``
— sem etapa separada de Cypher/Neo4j (removidos na feature 009).
"""

import logging
import uuid

from rag import chunks as modulo_chunks
from rag import config as rag_config
from rag import embeddings, leitura
from rag.backend_vetorial import apagar_por_documento, inserir_chunks
from rag.models import RagChunk, RagDocumento, TenantRagConfig

logger = logging.getLogger(__name__)

ESCOPOS_VALIDOS = ("empresa", "departamento", "agente")


def _resolver_config_rag(tenant) -> TenantRagConfig | None:
    """Busca a configuracao RAG do tenant, se existir."""
    try:
        return TenantRagConfig.objects.filter(tenant=tenant).first()
    except Exception:  # noqa: BLE001
        return None


def indexar_documento(
    department,
    caminho: str,
    *,
    tamanho: int | None = None,
    overlap: int | None = None,
    overlap_tipo: str | None = None,
    modo: str | None = None,
    escopo: str = "departamento",
    agent_template=None,
    metadados_doc: dict | None = None,
) -> RagDocumento:
    """Indexa um documento na camada de escopo informada.

    Os parametros de chunking (tamanho, overlap, modo) sao resolvidos
    com prioridade:
      1. Argumentos explicitos (se fornecidos)
      2. Config do tenant (TenantRagConfig)
      3. Defaults globais

    Args:
        department: instancia de `multi_tenant.Department` (define o tenant).
        caminho: caminho do arquivo a indexar.
        tamanho: tamanho do chunk (None = usar config do tenant/default).
        overlap: overlap do chunk (None = usar config do tenant/default).
        overlap_tipo: 'quantidade' ou 'percentual' (None = config).
        modo: modo de chunking 'caracteres' ou 'paragrafos' (None = config).
        escopo: camada de indexacao (``empresa``, ``departamento`` ou
            ``agente``).
        agent_template: instancia de `agente_runtime.AgentTemplate` (camada
            ``agente``).
        metadados_doc: dict com metadados do documento (titulo, autor, etc).

    Returns:
        RagDocumento em estado terminal: ``INDEXED`` em sucesso ou
        ``FAILED`` com ``erro`` preenchido (T144 — nunca retorna
        ``PENDING``; excecao so ocorre antes de criar o registro).
    """
    if escopo not in ESCOPOS_VALIDOS:
        raise ValueError(f"Escopo invalido: {escopo}")
    if escopo == "agente" and agent_template is None:
        raise ValueError("Escopo 'agente' exige o parametro agent_template.")

    tenant = department.tenant
    rag_cfg = _resolver_config_rag(tenant)

    # Resolucao de config com prioridade: args > tenant > global
    if tamanho is None:
        tamanho = rag_cfg.chunk_tamanho if rag_cfg else rag_config.CHUNK_TAMANHO
    if overlap is None:
        overlap = rag_cfg.chunk_overlap if rag_cfg else rag_config.CHUNK_OVERLAP
    if overlap_tipo is None:
        overlap_tipo = rag_cfg.chunk_overlap_tipo if rag_cfg else "percentual"
    if modo is None:
        modo = rag_cfg.chunk_modo if rag_cfg else "caracteres"

    meta = metadados_doc or {}
    nome_arquivo = caminho.split("\\")[-1].split("/")[-1]

    documento = RagDocumento.objects.create(
        tenant=tenant if escopo == "empresa" else None,
        department=department if escopo != "empresa" else None,
        agent_template=agent_template if escopo == "agente" else None,
        escopo=escopo,
        document_name=meta.get("document_name", nome_arquivo),
        titulo=meta.get("titulo", ""),
        autor=meta.get("autor", ""),
        fonte=meta.get("fonte", ""),
        idioma=meta.get("idioma", ""),
        total_paginas=meta.get("total_paginas"),
        data_criacao_doc=meta.get("data_criacao_doc", ""),
        tags=meta.get("tags", ""),
        mime_type=meta.get("mime_type", ""),
        status="PENDING",
    )

    try:
        texto = leitura.ler_arquivo(caminho)
        fatias = modulo_chunks.fatiar_texto(
            texto,
            tamanho=tamanho,
            overlap=overlap,
            overlap_tipo=overlap_tipo,
            modo=modo,
        )
        documentos = [f.texto for f in fatias]

        tenant_id = str(tenant.id)
        department_id = str(department.id)
        agent_template_id = str(agent_template.id) if agent_template else None

        vetores = embeddings.gerar_embeddings(documentos, tenant=tenant)
        chunks_db = []
        for fatia, vetor in zip(fatias, vetores, strict=False):
            chroma_id = str(uuid.uuid4())
            chunks_db.append(
                {
                    "texto": fatia.texto,
                    "vetor": vetor,
                    "chroma_id": chroma_id,
                    "source_reference": fatia.origem,
                    "document_name": documento.document_name,
                    "titulo": documento.titulo,
                    "autor": documento.autor,
                    "fonte": documento.fonte,
                    "idioma": documento.idioma,
                    "tags": documento.tags,
                }
            )
            RagChunk.objects.create(
                document=documento,
                escopo=escopo,
                tenant=tenant if escopo == "empresa" else None,
                department=department if escopo != "empresa" else None,
                agent_template=agent_template if escopo == "agente" else None,
                chunk_index=fatia.indice,
                content=fatia.texto,
                chroma_id=chroma_id,
                source_reference=fatia.origem,
            )

        inserir_chunks(
            tenant_id=tenant_id,
            department_id=department_id,
            escopo=escopo,
            agent_template_id=agent_template_id,
            chunks=chunks_db,
            tenant=tenant,
        )

        # Re-indexação limpa POR DOCUMENTO (issue #22): apaga só os chunks
        # deste document_name na camada, preservando os demais documentos.
        # A apagação ocorre APÓS a inserção bem-sucedida dos novos chunks e
        # preserva os chroma_ids recém-inseridos (excluir_chroma_ids), para
        # garantir atomicidade: se a inserção falhar, a excecao sobe para o
        # except de indexar_documento, o documento fica FAILED no Postgres,
        # mas os chunks antigos permanecem no indice vetorial.
        # Antes (issue #22): apagava a camada inteira com apagar_por_escopo,
        # destruindo documentos anteriores do mesmo escopo.
        novos_chroma_ids = [str(chunk["chroma_id"]) for chunk in chunks_db]
        apagar_por_documento(
            tenant_id=tenant_id,
            escopo=escopo,
            document_name=documento.document_name,
            department_id=department_id,
            agent_template_id=agent_template_id,
            excluir_chroma_ids=novos_chroma_ids,
        )

        # Grafo (feature 009): sem etapa separada — as triplas do documento
        # sao extraidas e validadas pelo ``ExtratorGrafo`` e gravadas com
        # as memorias no EpochDB (``metadata.triples``).
        logger.info("Documento %s indexado no EpochDB (KG via triplas).", caminho)

        documento.status = "INDEXED"
        documento.chunk_total = len(chunks_db)
        documento.save(update_fields=["status", "chunk_total"])
        return documento

    except Exception as exc:  # noqa: BLE001
        from rag.erros import RagErro

        logger.exception("Falha ao indexar documento %s", caminho)

        if isinstance(exc, RagErro):
            # ModeloEmbeddingInvalido, LeituraArquivoFalhou,
            # DimensaoEmbeddingIncompativel, ... — mensagem pt-BR pronta.
            erro_msg = str(exc)
        elif isinstance(exc, FileNotFoundError):
            erro_msg = f"Arquivo nao encontrado: {caminho}"
        elif "MarkItDown" in type(exc).__name__ or "convert" in str(exc).lower():
            erro_msg = (
                "Nao foi possivel ler o arquivo. "
                "Verifique se o formato e suportado (PDF, DOCX, XLSX, PPTX, CSV, TXT)."
            )
        else:
            erro_msg = f"Erro durante a indexacao: {type(exc).__name__}: {exc}"

        # T144: contrato terminal — sempre que o registro existe, ele
        # termina em FAILED (com erro preenchido) e e retornado, nao
        # levantado: o chamador precisa do doc id/status para informar
        # o usuario. Falhas ANTES do create continuam levantando excecao.
        documento.status = "FAILED"
        documento.erro = erro_msg
        documento.save(update_fields=["status", "erro"])
        return documento
