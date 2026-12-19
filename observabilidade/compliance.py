# TRACE: 008-alta-coesao-baixo-acoplamento | LGPD + PL 2338: anonimização, exportação, retenção, DPIA | sha256:247938c4
"""Compliance engine — LGPD + PL do Senado (PL 2338/2023).

Fornece funcoes para anonimizacao, exportacao, retencao e relatorios
de impacto de protecao de dados (DPIA).

Uso:
    from observabilidade.compliance import (
        anonymizar_logs,
        exportar_dados,
        limpar_retidos,
        gerar_dpia,
    )
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import timedelta
from pathlib import Path

from django.utils import timezone

logger = logging.getLogger(__name__)

_CPF_RE = re.compile(r"(?<!\d)(\d{11}|\d{3}\.\d{3}\.\d{3}-\d{2})(?!\d)")


def _mascarar_cpf(valor: str) -> str:
    """Mascara CPF em texto preservando apenas os dois últimos dígitos."""
    if not isinstance(valor, str):
        return valor
    return _CPF_RE.sub(lambda m: f"***.***.***-{re.sub(r'\D', '', m.group(0))[-2:]}", valor)


def _contém_cpf_em_claro(valor):
    if isinstance(valor, str):
        return bool(_CPF_RE.search(valor))
    if isinstance(valor, dict):
        return any(_contém_cpf_em_claro(v) for v in valor.values())
    if isinstance(valor, (list, tuple, set)):
        return any(_contém_cpf_em_claro(v) for v in valor)
    return False


def _sanitizar_item(valor):
    if isinstance(valor, str):
        return _mascarar_cpf(valor)
    if isinstance(valor, dict):
        return {k: _sanitizar_item(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_sanitizar_item(v) for v in valor]
    if isinstance(valor, tuple):
        return tuple(_sanitizar_item(v) for v in valor)
    return valor


def sanitizar_dados(valor):
    """Mascara CPF em texto/estruturas aninhadas (reaproveita regra LGPD unica)."""
    return _sanitizar_item(valor)


def anonymizar_logs(tenant_id: str, dias: int = 90) -> int:
    """Anonimiza dados pessoais dos logs (Art. 15 LGPD).

    Transforma employee_id em hash irreversivel e remove prompts.

    Args:
        tenant_id: ID do tenant
        dias: Só anonimiza registros mais antigos que este prazo (padrao: 90)

    Returns:
        Numero de registros anonimizados
    """
    from agente_runtime.models import AgentTraceEvent

    queryset = AgentTraceEvent.objects.filter(
        session__employee__department__tenant_id=tenant_id,
        created_at__lt=timezone.now() - timedelta(days=dias),
    )

    alterados: list = []
    for evento in queryset:
        detalhe = evento.detalhe or {}
        alterado = False

        # Anonimizar employee_id
        if "employee_id" in detalhe:
            eid = detalhe.pop("employee_id")
            detalhe["employee_id_hash"] = hashlib.sha256(str(eid).encode()).hexdigest()[:16]
            alterado = True

        # Anonimizar prompt e metadados sensíveis em qualquer profundidade
        if "prompt" in detalhe:
            prompt = detalhe["prompt"]
            if isinstance(prompt, str):
                if _contém_cpf_em_claro(prompt):
                    detalhe["prompt"] = _mascarar_cpf(prompt)
                else:
                    detalhe["prompt"] = "[DADOS PESSOAIS REMOVIDOS]"
                alterado = True

        if isinstance(detalhe, dict):
            detalhe_sanitizado = _sanitizar_item(detalhe)
            if detalhe_sanitizado != detalhe:
                detalhe = detalhe_sanitizado
                alterado = True

        if alterado:
            evento.detalhe = detalhe
            alterados.append(evento)

    # Um UPDATE em lote em vez de um save() por registro: a saída é a mesma
    # (mesmos registros, mesmo detalhe) com muito menos round-trips.
    if alterados:
        AgentTraceEvent.objects.bulk_update(alterados, ["detalhe"], batch_size=500)

    count = len(alterados)
    logger.info("Anonimizados %d registros para tenant %s", count, tenant_id)
    return count


def exportar_dados(tenant_id: str) -> dict:
    """Exporta todos os dados do tenant (Art. 18 LGPD).

    Args:
        tenant_id: ID do tenant

    Returns:
        Dict com todos os dados do tenant
    """
    from agente_runtime.models import AgentTraceEvent, CustoRecurso
    from auditoria.models import TransacaoFinanceira
    from memoria_agentica.models import MemoriaNota, SessaoMemoria

    return {
        "tenant_id": str(tenant_id),
        "data_exportacao": timezone.now().isoformat(),
        "trace_events": list(
            AgentTraceEvent.objects.filter(
                session__employee__department__tenant_id=tenant_id
            ).values("id", "turn", "tipo", "no", "detalhe", "custo", "created_at")
        ),
        "custos": list(
            CustoRecurso.objects.filter(tenant_id=tenant_id).values(
                "id",
                "momento",
                "recurso",
                "provedor",
                "modelo",
                "quantidade",
                "unidade",
                "custo",
                "created_at",
            )
        ),
        "memoria_notas": list(
            MemoriaNota.objects.filter(tenant_id=tenant_id).values(
                "id",
                "tipo",
                "conteudo",
                "confianca",
                "verificado",
                "expirada",
                "quarentenada",
                "fonte",
                "tags",
                "criado_em",
                "atualizado_em",
                "usuario_id",
                "agente_id",
                "department_id",
            )
        ),
        "sessao_memoria": list(
            SessaoMemoria.objects.filter(nota__tenant_id=tenant_id).values(
                "id",
                "session_id",
                "acao",
                "timestamp",
                "nota_id",
                "procedimento_id",
            )
        ),
        "transacoes_financeiras": list(
            TransacaoFinanceira.objects.filter(tenant_id=tenant_id).values(
                "id",
                "department_id",
                "session_id",
                "execution_request_id",
                "ferramenta",
                "operacao",
                "valor",
                "moeda",
                "destinatario_nome",
                "destinatario_documento",
                "destinatario_chave",
                "descricao",
                "payload_proposto",
                "status",
                "aprovador_id",
                "aprovado_em",
                "motivo_decisao",
                "resultado_resumo",
                "protocolo_externo",
                "created_at",
                "updated_at",
            )
        ),
    }


def _consultas_retencao(tenant_id: str, *, corte_operacional, corte_auditoria) -> dict:
    """Querysets vencidos **sempre** filtrados por tenant.

    Cada queryset é escopado ao tenant: a rotina de conformidade de uma
    empresa nunca toca dados de outra (T181). As tabelas de auditoria
    (PL 2338) usam o prazo de retenção completa, não o operacional.
    """
    from agente_runtime.models import AgentSession, AgentTraceEvent, CustoRecurso, SessionStep
    from auditoria.models import SessionIO, TransacaoFinanceira
    from memoria_agentica.models import DreamingJob, MemoriaNota
    from multi_tenant.models import ApprovalRecord, ExecutionAuditRecord
    from rag.models import RagChunkSelecionado, RagTrilhaConsulta

    caminho_tenant = "session__employee__department__tenant_id"
    return {
        "trace_events": AgentTraceEvent.objects.filter(
            **{caminho_tenant: tenant_id},
            created_at__lt=corte_operacional,
        ),
        "custos": CustoRecurso.objects.filter(
            tenant_id=tenant_id,
            created_at__lt=corte_operacional,
        ),
        "passos_sessao": SessionStep.objects.filter(
            session__employee__department__tenant_id=tenant_id,
            created_at__lt=corte_operacional,
        ),
        # Item 32: a conversa integral (IOs de sessao) segue o prazo
        # operacional — dado sensivel sai o antes possivel (LGPD).
        "session_io": SessionIO.objects.filter(
            session__employee__department__tenant_id=tenant_id,
            created_at__lt=corte_operacional,
        ),
        "sessoes": AgentSession.objects.filter(
            employee__department__tenant_id=tenant_id,
            created_at__lt=corte_operacional,
        ),
        "auditoria_execucao": ExecutionAuditRecord.objects.filter(
            execution_request__tenant_id=tenant_id,
            created_at__lt=corte_auditoria,
        ),
        "aprovacoes": ApprovalRecord.objects.filter(
            execution_request__tenant_id=tenant_id,
            created_at__lt=corte_auditoria,
        ),
        # Trilha financeira: auditoria PL 2338 (prazo completo).
        "transacoes_financeiras": TransacaoFinanceira.objects.filter(
            tenant_id=tenant_id,
            created_at__lt=corte_auditoria,
        ),
        # Trilhas de rastreamento RAG (auditoria de decisão de IA)
        "rag_trilhas": RagTrilhaConsulta.objects.filter(
            tenant_id=tenant_id,
            created_at__lt=corte_auditoria,
        ),
        "rag_chunks_selecionados": RagChunkSelecionado.objects.filter(
            trilha__tenant_id=tenant_id,
            created_at__lt=corte_auditoria,
        ),
        "memoria_notas_expiradas": MemoriaNota.objects.filter(
            tenant_id=tenant_id,
            expirada=True,
        ),
        "memoria_notas_antigas": MemoriaNota.objects.filter(
            tenant_id=tenant_id,
            criado_em__lt=corte_operacional,
            expirada=False,
            confianca__lt=0.3,
            verificado=False,
        ),
        "dreaming_jobs_antigos": DreamingJob.objects.filter(
            tenant_id=tenant_id,
            status__in=["concluido", "falhou"],
            concluido_em__lt=corte_operacional,
        ),
    }


def limpar_retidos(
    tenant_id: str,
    *,
    dias: int | None = None,
    dias_auditoria: int | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Remove dados do tenant fora do prazo de retenção.

    Todo recorte é escopado ao ``tenant_id``: um tenant nunca apaga dados de
    outro (T181). Cobre as tabelas operacionais (traces, custos, passos,
    sessões e IOs de sessão) e as de auditoria (registro de execução e
    aprovações), que
    seguem o prazo completo da PL 2338.

    Args:
        tenant_id: tenant dono dos dados a eliminar.
        dias: prazo operacional; quando ``None``, usa
            ``settings.OBSERVABILIDADE_RETENCAO_TOTAL_DIAS``.
        dias_auditoria: prazo da trilha de auditoria; quando ``None``, usa
            ``settings.OBSERVABILIDADE_RETENCAO_COMPLETA_DIAS``.
        dry_run: quando ``True``, apenas conta o que seria removido.

    Returns:
        Dicionário ``{tabela: quantidade}`` (quantidades efetivamente
        removidas, ou contagem quando ``dry_run``).
    """
    from django.conf import settings

    if not tenant_id:
        raise ValueError("tenant_id é obrigatório: retenção nunca roda cross-tenant")

    dias_operacional = dias if dias is not None else settings.OBSERVABILIDADE_RETENCAO_TOTAL_DIAS
    dias_completos = (
        dias_auditoria
        if dias_auditoria is not None
        else settings.OBSERVABILIDADE_RETENCAO_COMPLETA_DIAS
    )
    agora = timezone.now()
    consultas = _consultas_retencao(
        tenant_id,
        corte_operacional=agora - timedelta(days=dias_operacional),
        corte_auditoria=agora - timedelta(days=dias_completos),
    )

    removidos: dict[str, int] = {}
    for tabela, queryset in consultas.items():
        if dry_run:
            removidos[tabela] = queryset.count()
            continue
        # C2: purge best-effort no EpochDB para notas de memória removidas.
        if tabela.startswith("memoria_notas"):
            try:
                from memoria_agentica.services.epoch_adapter import EpochAdapter
                from memoria_agentica.services.governanca import ServicoGovernancaMemoria

                notas = list(queryset.only("id", "tenant_id", "epochdb_id"))
                adapter = EpochAdapter(tenant_id=str(tenant_id), namespace="retencao")
                svc = ServicoGovernancaMemoria(adapter=adapter)
                svc._purgar_epochdb(notas, hard=False)
            except Exception:
                logger.warning(
                    "Purge EpochDB best-effort falhou na retenção",
                    extra={"tenant_id": str(tenant_id), "tabela": tabela},
                    exc_info=True,
                )
        # Cascata do Django cuida dos dependents (steps ao apagar a sessão).
        total, _detalhes = queryset.delete()
        removidos[tabela] = total

    logger.info(
        "Retencao tenant=%s operacional=%dd auditoria=%dd dry_run=%s removidos=%s",
        str(tenant_id)[:8],
        dias_operacional,
        dias_completos,
        dry_run,
        removidos,
    )
    return removidos


def limpar_quarentena_arquivos(
    *,
    dias_quarentena: int | None = None,
    dias_backup: int | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Remove arquivos antigos da quarentena e backups expirados.

    A quarentena armazena exclusoes soft-delete (30 dias padrao) e backups
    automáticos (7 dias padrao). Arquivos mais antigos que o prazo sao
    removidos permanentemente.

    Args:
        dias_quarentena: prazo para arquivos em quarentena (default: 30, via
            settings.FERRAMENTAS_OS_QUARANTENIA_DIAS).
        dias_backup: prazo para backups (default: 7, via
            settings.FERRAMENTAS_OS_BACKUP_RETENCAO_DIAS).
        dry_run: quando True, apenas conta o que seria removido.

    Returns:
        Dicionario com contagens por categoria removida.
    """
    from django.conf import settings

    quarentena_dir = Path(
        getattr(
            settings,
            "FERRAMENTAS_OS_QUARANTENIA_DIR",
            settings.BASE_DIR / "data" / "quarentena",
        )
    )

    dias_q = (
        dias_quarentena
        if dias_quarentena is not None
        else getattr(settings, "FERRAMENTAS_OS_QUARANTENIA_DIAS", 30)
    )
    dias_b = (
        dias_backup
        if dias_backup is not None
        else getattr(settings, "FERRAMENTAS_OS_BACKUP_RETENCAO_DIAS", 7)
    )

    agora = timezone.now()
    corte_quarentena = agora - timedelta(days=dias_q)
    corte_backup = agora - timedelta(days=dias_b)

    removidos: dict[str, int] = {"quarentena": 0, "backup": 0}

    if not quarentena_dir.exists():
        return removidos

    for pasta_dia in sorted(quarentena_dir.iterdir()):
        if not pasta_dia.is_dir():
            continue
        try:
            data_pasta = timezone.datetime.fromisoformat(pasta_dia.name)
        except ValueError:
            # Nome de pasta nao e uma data valida: ignora ou trata como antigo
            data_pasta = None

        for arquivo in pasta_dia.iterdir():
            if not arquivo.is_file():
                continue
            mtime = arquivo.stat().st_mtime
            mtime_dt = timezone.datetime.fromtimestamp(mtime, tz=timezone.utc)

            # Decide o prazo: backups (_backup) tem prazo diferente
            eh_backup = pasta_dia.name == "_backup" or "_backup" in str(arquivo)
            corte = corte_backup if eh_backup else corte_quarentena

            if mtime_dt < corte:
                if dry_run:
                    categoria = "backup" if eh_backup else "quarentena"
                    removidos[categoria] += 1
                else:
                    arquivo.unlink()
                    categoria = "backup" if eh_backup else "quarentena"
                    removidos[categoria] += 1

        # Remove pasta de data vazia apos processar
        if not dry_run and not any(pasta_dia.iterdir()):
            try:
                pasta_dia.rmdir()
            except OSError:
                pass

    logger.info(
        "Limpeza quarentena dias_q=%dd dias_b=%dd dry_run=%s removidos=%s",
        dias_q,
        dias_b,
        dry_run,
        removidos,
    )
    return removidos


def gerar_dpia(tenant_id: str) -> dict:
    """Gera Relatorio de Protecao de Dados (Art. 26 LGPD).

    Args:
        tenant_id: ID do tenant

    Returns:
        Dict com o DPIA completo
    """
    return {
        "identificacao_controlador": "Batente",
        "encarregado": "DPO (a definir)",
        "tenant_id": str(tenant_id),
        "descricao_processamento": "Observabilidade de decisoes IA via LLM",
        "finalidade": "Compliance, seguranca, controle de custo",
        "base_legal": "Legitimo interesse (Art. 7o, IX) + Obrigacao legal (Art. 7o, II)",
        "dados_coletados": [
            "Prompt de LLM (textos enviados ao modelo)",
            "Resposta do LLM (textos gerados pelo modelo)",
            "Reasoning/thinking do LLM (raciocinio interno)",
            "Tokens (quantidade, nao conteudo)",
            "Custo (valor em USD)",
            "Latencia (milissegundos)",
        ],
        "categorias_titulares": "Funcionarios do tenant",
        "medidas_seguranca": [
            "Tenant isolation (dados separados por empresa)",
            "Criptografia em transito (TLS)",
            "Acesso restrito (autenticacao + autorizacao)",
            "Audit trail imutavel",
            "Retencao configuravel",
        ],
        "riscos_identificados": [
            "Exposicao de prompts (MEDIO) -> Mitigacao: anonimizacao",
            "Custo excessivo (BAIXO) -> Mitigacao: limites por tenant",
            "Decisao errada (MEDIO) -> Mitigacao: evals automaticos",
        ],
        "risco_geral": "BAIXO",
        "data_geracao": timezone.now().isoformat(),
        "validade": "6 meses",
    }


def exportar_dados_json(tenant_id: str, caminho: str) -> str:
    """Exporta dados do tenant para arquivo JSON.

    Args:
        tenant_id: ID do tenant
        caminho: Caminho do arquivo de saida

    Returns:
        Caminho do arquivo criado
    """
    dados = exportar_dados(tenant_id)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2, default=str)
    logger.info("Dados exportados para %s", caminho)
    return caminho


def _detalhe_anonimizado(detalhe: dict) -> bool:
    """Verifica se o detalhe de um evento ja esta anonimizado.

    Considera anonimizado quando nao contem chaves sensiveis em claro:
    "employee_id" ou "prompt" com valor real.
    """
    if not isinstance(detalhe, dict):
        return True
    if "employee_id" in detalhe:
        return False
    if _contém_cpf_em_claro(detalhe):
        return False
    prompt = detalhe.get("prompt")
    if prompt and prompt != "[DADOS PESSOAIS REMOVIDOS]":
        return False
    return True


def pct_logs_vencidos_anonimizados(tenant_id: str, dias: int = 90) -> float:
    """Proporcao de eventos vencidos (fora do prazo) ja anonimizados.

    Metrica LGPD correta: 1.0 quando nao ha dados sensiveis vencidos
    em claro. Banco sem registros vencidos e considerado conforme.

    Args:
        tenant_id: ID do tenant
        dias: Prazo a partir do qual o registro deve estar anonimizado

    Returns:
        Float entre 0.0 e 1.0
    """
    from agente_runtime.models import AgentTraceEvent

    vencidos = AgentTraceEvent.objects.filter(
        session__employee__department__tenant_id=tenant_id,
        created_at__lt=timezone.now() - timedelta(days=dias),
    )
    total = vencidos.count()
    if total == 0:
        return 1.0
    anonimizados = sum(1 for e in vencidos.iterator() if _detalhe_anonimizado(e.detalhe or {}))
    return anonimizados / total


def pct_dentro_retencao(tenant_id: str, dias: int = 90) -> float:
    """Proporcao de registros (traces + custos) dentro do prazo de retencao.

    Metrica LGPD correta: 1.0 quando nao existe nada mais antigo que a
    politica de retencao ainda armazenado.

    Args:
        tenant_id: ID do tenant
        dias: Periodo de retencao em dias

    Returns:
        Float entre 0.0 e 1.0
    """
    from agente_runtime.models import AgentTraceEvent, CustoRecurso

    filtro_trace = AgentTraceEvent.objects.filter(
        session__employee__department__tenant_id=tenant_id
    )
    filtro_custo = CustoRecurso.objects.filter(tenant_id=tenant_id)

    total = filtro_trace.count() + filtro_custo.count()
    if total == 0:
        return 1.0

    cutoff = timezone.now() - timedelta(days=dias)
    dentro = (
        filtro_trace.filter(created_at__gte=cutoff).count()
        + filtro_custo.filter(created_at__gte=cutoff).count()
    )
    return dentro / total


def rate_limit_por_tenant(
    tenant_id: str,
    *,
    limite: int = 100,
    janela_segundos: int = 60,
) -> tuple[bool, int]:
    """Rate limit por tenant usando o cache compartilhado (Redis em producao).

    Garante que o limite seja respeitado globalmente entre workers, nao
    apenas por processo (gap GB-10, issue #10).

    Args:
        tenant_id: ID do tenant a ser rate-limited.
        limite: Numero máximo de requisicoes por janela.
        janela_segundos: Duracao da janela em segundos.

    Returns:
        Tupla (permitido, restantes) onde permitido e False quando o limite
        foi excedido.
    """
    from django.core.cache import cache

    if not tenant_id:
        raise ValueError("tenant_id e obrigatorio: rate limit nunca roda cross-tenant")

    chave = f"rate_limit:tenant:{tenant_id}"

    # Incremento atomico: incr e verificacao em uma unica operacao Redis.
    # Evita corrida onde dois workers leem o mesmo valor e ambos passam pelo limite.
    novo = cache.incr(chave)
    if novo == 1:
        cache.expire(chave, janela_segundos)

    if novo > limite:
        return False, 0

    restantes = max(0, limite - novo)
    return True, restantes


def dedup_evento_auditoria(
    tenant_id: str,
    tipo_evento: str,
    identificador_externo: str,
    *,
    ttl_segundos: int = 86400,
) -> bool:
    """Deduplicacao de eventos de auditoria via cache compartilhado.

    Impede que o mesmo evento de auditoria seja gravado duas vezes em
    workers diferentes (gap GB-10, issue #10).

    Args:
        tenant_id: ID do tenant.
        tipo_evento: Tipo do evento de auditoria.
        identificador_externo: ID externo do evento (ex: ID de requisicao).
        ttl_segundos: Tempo de vida da chave de deduplicacao (default 24h).

    Returns:
        True se o evento e novo (deve ser gravado), False se e duplicado.
    """
    from django.core.cache import cache

    if not tenant_id or not tipo_evento or not identificador_externo:
        raise ValueError("todos os argumentos sao obrigatorios")

    chave = f"audit:dedup:{tenant_id}:{tipo_evento}:{identificador_externo}"
    criado = cache.add(chave, "1", ttl_segundos)
    return bool(criado)
