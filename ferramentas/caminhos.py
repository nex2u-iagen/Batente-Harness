# TRACE: 008-alta-coesao-baixo-acoplamento | Resolução de caminhos de arquivo escopada por tenant/department (T135). | sha256:7eb65401
"""Resolução de caminhos de arquivo escopada por tenant/department (T135).

Toda tool de I/O do ToolBus resolve ``caminho``/``entrada``/``saida`` contra
a sandbox ``BASE_DIR/data/sandbox/<tenant>/<department>/``. Caminho relativo
é ancorado na raiz; absoluto só vale se já estiver dentro dela; ``..`` e
symlinks que escapam viram :class:`CaminhoBloqueado` com
``SecurityEvent(event_type="path_traversal")`` (best-effort, mesmo padrão de
``permissoes/mcp_stdio.py``).

Rationale: sem um helper único, só ``file_skill_office`` validava caminho —
``ler_pdf``/``gerar_excel`` liam e gravavam qualquer caminho que o LLM
escrevesse (leitura/escrita arbitrária via prompt injection). O decorator
:func:`com_caminhos` aplica a regra no bind das tools sem repetir
try/except em 14 funções (um módulo, um mecanismo, por conceito).
"""

from __future__ import annotations

import functools
import inspect
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["CaminhoBloqueado", "com_caminhos", "raiz_sandbox", "resolver_caminho"]


class CaminhoBloqueado(Exception):
    """Caminho fora da sandbox do tenant/department (traversal ou absoluto alheio)."""


def raiz_sandbox(tenant_id: object, department_id: object = None) -> Path:
    """Raiz de arquivos do escopo (``data/sandbox/<tenant>/<department>``).

    Args:
        tenant_id: id do tenant; ausente vira ``anon``.
        department_id: id do department (opcional) — subdiretório da raiz.

    Returns:
        Caminho absoluto (ainda não criado em disco).
    """
    from django.conf import settings

    raiz = Path(settings.BASE_DIR) / "data" / "sandbox" / str(tenant_id or "anon")
    if department_id:
        raiz = raiz / str(department_id)
    return raiz


def _auditar_bloqueio(caminho: str) -> None:
    """Registra a tentativa em ``SecurityEvent`` (best-effort) e em log."""
    logger.warning("[caminhos] caminho bloqueado | %s", caminho)
    from permissoes.models import SecurityEvent

    try:
        SecurityEvent.objects.create(
            event_type="path_traversal",
            action=str(caminho)[:255],
            reason=f"fora da sandbox do tenant: {caminho}"[:500],
            severity="HIGH",
        )
    except Exception:
        # Auditoria best-effort: o bloqueio precisa acontecer mesmo com o
        # banco indisponível (falha logada, nunca silenciosa).
        logger.exception("[caminhos] falha ao gravar SecurityEvent | %s", caminho)


def resolver_caminho(
    caminho: str,
    contexto: dict | None = None,
    *,
    operacao_requer_escrita: bool = False,
    verificar_tamanho_max: bool = True,
) -> Path:
    """Resolve um caminho de tool dentro da sandbox do tenant/department.

    Blindagem estendida (design _reversa_sdd/ferramentas_os/design.md):
    - Valida contra RaizAutorizada quando existe para o tenant.
    - Bloqueia escrita em raiz modo "leitura".
    - Bloqueia arquivo que excede tamanho_max_arquivo_mb.
    - Nunca retorna caminho fora da raiz; falha fechado em qualquer exceção.

    Args:
        caminho: valor vindo do LLM (relativo à sandbox ou absoluto dentro dela).
        contexto: ctx da tool (``tenant_id``/``department_id``).
        operacao_requer_escrita: se a operação grava/modifica no FS.
        verificar_tamanho_max: se deve verificar tamanho_max_arquivo_mb do arquivo existente.

    Returns:
        Caminho absoluto validado.

    Raises:
        CaminhoBloqueado: caminho vazio, fora da raiz, modo incompatível ou tamanho excedido.
    """
    if not isinstance(caminho, str) or not caminho.strip():
        raise CaminhoBloqueado("Caminho vazio.")
    contexto = contexto or {}
    tenant_id = contexto.get("tenant_id")
    department_id = contexto.get("department_id")

    # 1. Determinar a raiz: RaizAutorizada do banco (se existir) ou sandbox fixa.
    raiz = None
    raiz_autorizada_obj = None
    if tenant_id:
        try:
            from ferramentas.models import RaizAutorizada

            raizes = RaizAutorizada.objects.filter(
                tenant_id=tenant_id, ativo=True
            ).select_related("department")
            if department_id:
                raizes = raizes.filter(department_id=department_id)
            for raiz_candidata in raizes:
                try:
                    cand = Path(raiz_candidata.caminho_absoluto).resolve(strict=True)
                except (FileNotFoundError, OSError):
                    continue
                # A própria raiz não pode ser symlink escapante.
                try:
                    raiz_pai = cand.parent.resolve(strict=True)
                except (FileNotFoundError, OSError):
                    raiz_pai = cand.parent
                if raiz_pai != cand.parent and not cand.is_relative_to(raiz_pai):
                    continue
                raiz = cand
                raiz_autorizada_obj = raiz_candidata
                break
        except Exception:  # noqa: BLE001, S110
            # Se o banco não estiver disponível, cai para sandbox fixa.
            pass

    if raiz is None:
        raiz = raiz_sandbox(tenant_id, department_id).resolve()

    bruto = Path(caminho.strip())
    alvo = (bruto if bruto.is_absolute() else raiz / bruto).resolve()

    # 2. is_relative_to após resolve: protege contra ../ e symlink escape.
    if not alvo.is_relative_to(raiz):
        _auditar_bloqueio(caminho)
        raise CaminhoBloqueado(f"Caminho fora da sandbox permitida: {caminho}")

    # 3. Modo de operação: escrita bloqueada em raiz modo "leitura".
    if (
        operacao_requer_escrita
        and raiz_autorizada_obj is not None
        and raiz_autorizada_obj.modo == "leitura"
    ):
        _auditar_bloqueio(caminho)
        raise CaminhoBloqueado(
            f"Raiz '{raiz_autorizada_obj.caminho_absoluto}' está em modo leitura; "
            "escrita não permitida."
        )

    # 4. Limite de tamanho (só quando o arquivo já existe e for leitura/escrita de conteúdo).
    if (
        verificar_tamanho_max
        and alvo.exists()
        and alvo.is_file()
        and raiz_autorizada_obj is not None
    ):
        try:
            tamanho = alvo.stat().st_size
        except OSError as exc:
            raise CaminhoBloqueado(
                f"Não foi possível ler tamanho de {alvo}: {exc}"
            ) from exc
        limite = raiz_autorizada_obj.tamanho_max_arquivo_mb * 1024 * 1024
        if tamanho > limite:
            raise CaminhoBloqueado(
                f"Arquivo {tamanho} bytes excede limite {limite} bytes da raiz."
            )

    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _auditar_bloqueio(caminho)
        raise CaminhoBloqueado(
            f"Não foi possível preparar a sandbox para {caminho}: {exc}"
        ) from exc
    return alvo


def _registrar_artefatos_sessao(
    *,
    caminhos_resolvidos: list[str],
    ctx: dict | None,
    tool_nome: str,
    resultado: Any = None,
) -> None:
    """Registra arquivos gerados na sessão como artefatos baixáveis (best-effort)."""
    ctx = ctx or {}
    session_id = ctx.get("session_id")
    tenant_id = ctx.get("tenant_id")
    if not session_id or not tenant_id:
        return
    try:
        import mimetypes
        from pathlib import Path

        from agente_runtime.models import SessionArtifact

        candidatos = list(caminhos_resolvidos)
        if isinstance(resultado, dict):
            for chave in ("arquivo", "saida", "path", "caminho_saida"):
                valor = resultado.get(chave)
                if isinstance(valor, str) and valor:
                    candidatos.append(valor)
                elif isinstance(valor, list):
                    candidatos.extend([v for v in valor if isinstance(v, str)])

        raiz = raiz_sandbox(tenant_id, ctx.get("department_id")).resolve()
        vistos: set[str] = set()
        for caminho in candidatos:
            p = Path(str(caminho)).resolve()
            sp = str(p)
            if sp in vistos:
                continue
            vistos.add(sp)
            if not p.is_relative_to(raiz):
                continue
            if not p.exists() or not p.is_file():
                continue
            mime, _ = mimetypes.guess_type(p.name)
            SessionArtifact.objects.get_or_create(
                session_id=session_id,
                tenant_id=tenant_id,
                caminho_absoluto=sp,
                defaults={
                    "employee_id": ctx.get("employee_id") or None,
                    "nome_arquivo": p.name,
                    "mime_type": mime or "application/octet-stream",
                    "tamanho_bytes": p.stat().st_size,
                    "tool_nome": tool_nome or "",
                },
            )
    except Exception:
        logger.exception(
            "[caminhos] falha ao registrar artefato de sessão | %s", tool_nome
        )


def com_caminhos(
    *nomes: str,
    escrita: bool | tuple[str, ...] | list[str] = False,
    verificar_tamanho_max: bool = True,
) -> Callable:
    """Decorator de tool: resolve caminhos na sandbox antes de rodar.

    ``escrita`` pode ser ``True`` (todos os params são saída), ``False``
    (somente leitura) ou uma coleção com os nomes dos params de saída. Só
    params de saída geram artefato de sessão quando a tool retorna sucesso.
    """

    nomes_escrita = set(nomes) if escrita is True else set(escrita or [])

    def decorador(funcao: Callable) -> Callable:
        assinatura = inspect.signature(funcao)

        @functools.wraps(funcao)
        def interna(*args: Any, **kwargs: Any) -> Any:
            vinculo = assinatura.bind(*args, **kwargs)
            vinculo.apply_defaults()
            contexto = vinculo.arguments.get("ctx") or {}
            caminhos_saida: list[str] = []
            for nome in nomes:
                valor = vinculo.arguments.get(nome)
                if valor is None:
                    continue
                eh_escrita = nome in nomes_escrita
                try:
                    if isinstance(valor, (list, tuple)):
                        resolvidos = [
                            str(
                                resolver_caminho(
                                    str(item),
                                    contexto,
                                    operacao_requer_escrita=eh_escrita,
                                    verificar_tamanho_max=verificar_tamanho_max,
                                )
                            )
                            for item in valor
                        ]
                        vinculo.arguments[nome] = resolvidos
                        if eh_escrita:
                            caminhos_saida.extend(resolvidos)
                    else:
                        resolvido = str(
                            resolver_caminho(
                                str(valor),
                                contexto,
                                operacao_requer_escrita=eh_escrita,
                                verificar_tamanho_max=verificar_tamanho_max,
                            )
                        )
                        vinculo.arguments[nome] = resolvido
                        if eh_escrita:
                            caminhos_saida.append(resolvido)
                except CaminhoBloqueado as exc:
                    return {"erro": str(exc)}
            resultado = funcao(*vinculo.args, **vinculo.kwargs)
            if not (isinstance(resultado, dict) and resultado.get("erro")):
                _registrar_artefatos_sessao(
                    caminhos_resolvidos=caminhos_saida,
                    ctx=contexto,
                    tool_nome=getattr(funcao, "__name__", ""),
                    resultado=resultado,
                )
            return resultado

        return interna

    return decorador
