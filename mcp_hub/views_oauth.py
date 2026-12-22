# TRACE: 008-alta-coesao-baixo-acoplamento | Views OAuth 2.1 do MCP Hub. | sha256:1b275f2c
"""Views do fluxo OAuth 2.1 nativo do MCP Hub.

Implementa a conexao nativa de presets marcados com ``oauth_nativo`` (ex.:
Nubank oficial): descoberta RFC 9728/8414, cadastro dinamico de cliente
(RFC 7591), PKCE S256, autorizacao no app do provedor, retorno ao Batente e
troca do authorization code por token no backend. O token e guardado no
Vault; nada de PIN, senha ou codigo e solicitado no chat.
"""

from __future__ import annotations

import logging
import secrets
import time

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from interface_no_code.permissoes_ui import departamento_do, employee_atual, requerir_supervisor
from mcp_hub.models import McpActivationLog, McpPreset, McpServerConnector
from mcp_hub.services import oauth_nativo
from mcp_hub.services.credentials import credential_service
from mcp_hub.views import _sync_politica_mcp

logger = logging.getLogger(__name__)

CHAVE_SESSAO = "mcp_oauth_nativo_pendentes"
MAX_PENDENTES = 5
VALIDADE_SEGUNDOS = 600


def _pendentes_validos(request) -> dict:
    """Retorna os fluxos pendentes da sessao dentro da validade."""
    pendentes = request.session.get(CHAVE_SESSAO)
    if not isinstance(pendentes, dict):
        return {}
    agora = time.time()
    validos = {}
    for state, dados in pendentes.items():
        if not isinstance(dados, dict):
            continue
        try:
            criado_em = float(dados.get("criado_em") or 0)
        except (TypeError, ValueError):
            continue
        if criado_em >= agora - VALIDADE_SEGUNDOS:
            validos[state] = dados
    return validos


def _salvar_pendente(request, state: str, dados: dict) -> None:
    """Guarda (na sessao) o estado do fluxo OAuth aguardando retorno."""
    pendentes = _pendentes_validos(request)
    pendentes[state] = dados
    if len(pendentes) > MAX_PENDENTES:
        ordenados = sorted(pendentes.items(), key=lambda item: float(item[1].get("criado_em") or 0))
        pendentes = dict(ordenados[-MAX_PENDENTES:])
    request.session[CHAVE_SESSAO] = pendentes
    request.session.modified = True


def _consumir_pendente(request, state: str) -> dict | None:
    """Consome (uma unica vez) o fluxo pendente correspondente ao state."""
    pendentes = _pendentes_validos(request)
    dados = pendentes.pop(state, None)
    request.session[CHAVE_SESSAO] = pendentes
    request.session.modified = True
    return dados


def _destino_oauth(preset: McpPreset | None, connector: McpServerConnector | None):
    """Redirecionamento de retorno: detalhe se ha conector; senao ativar; senao lista."""
    if connector is not None:
        return redirect("mcp_hub:mcp_detalhe", connector_id=connector.id)
    if preset is not None:
        return redirect("mcp_hub:mcp_ativar_preset", preset_id=preset.id)
    return redirect("mcp_hub:mcp_lista")


def _iniciar_fluxo(
    request,
    preset: McpPreset,
    depto,
    *,
    connector: McpServerConnector | None = None,
) -> str:
    """Descobre metadados, registra cliente via DCR e monta a URL de autorizacao."""
    redirect_uri = request.build_absolute_uri(reverse("mcp_hub:mcp_oauth_callback"))
    metadados = oauth_nativo.descobrir_metadados(preset.endpoint_url)
    escopos = oauth_nativo.escopos_padrao(metadados)
    cliente = oauth_nativo.registrar_cliente(
        metadados,
        redirect_uri=redirect_uri,
        escopos=escopos,
        client_name=f"Batente - {preset.nome}",
    )
    state = secrets.token_urlsafe(32)
    code_verifier, code_challenge = oauth_nativo.gerar_pkce()
    url = oauth_nativo.montar_url_autorizacao(
        metadados,
        client_id=cliente["client_id"],
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=code_challenge,
        escopos=escopos,
    )

    emp = employee_atual(request)
    _salvar_pendente(
        request,
        state,
        {
            "preset_id": str(preset.id),
            "connector_id": str(connector.id) if connector is not None else "",
            "tenant_id": str(depto.tenant_id),
            "department_id": str(depto.id),
            "employee_id": str(emp.id) if emp is not None else "",
            "client_id": cliente["client_id"],
            "client_secret": cliente.get("client_secret", ""),
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
            "escopos": escopos,
            "metadados": metadados.para_dict(),
            "criado_em": time.time(),
        },
    )
    logger.info(
        "OAuth nativo iniciado | tenant=%s department=%s preset=%s connector=%s",
        depto.tenant_id,
        depto.id,
        preset.nome,
        connector.id if connector is not None else "novo",
    )
    return url


@require_POST
@requerir_supervisor
def mcp_oauth_iniciar(request, preset_id):
    """Inicia a conexao OAuth nativa de um preset ainda nao instalado."""
    depto = departamento_do(request)
    preset = get_object_or_404(McpPreset, pk=preset_id, is_active=True, oauth_nativo=True)

    if McpServerConnector.objects.filter(department=depto, name=preset.nome).exists():
        messages.warning(request, f"O MCP '{preset.nome}' ja esta instalado neste departamento.")
        return redirect("mcp_hub:mcp_lista")

    try:
        url = _iniciar_fluxo(request, preset, depto)
    except oauth_nativo.OAuthNativoErro as exc:
        logger.warning("OAuth nativo: falha ao iniciar conexao do preset %s: %s", preset.nome, exc)
        messages.error(request, str(exc))
        return redirect("mcp_hub:mcp_ativar_preset", preset_id=preset.id)
    except Exception:  # noqa: BLE001 - nao expor detalhes internos ao usuario
        logger.exception("OAuth nativo: erro inesperado ao iniciar preset %s", preset.nome)
        messages.error(
            request,
            "Nao foi possivel iniciar a conexao OAuth. Tente novamente em instantes.",
        )
        return redirect("mcp_hub:mcp_ativar_preset", preset_id=preset.id)
    return redirect(url)


@require_POST
@requerir_supervisor
def mcp_oauth_reconectar(request, connector_id):
    """Refaz a autorizacao OAuth nativa de um conector ja instalado."""
    depto = departamento_do(request)
    connector = get_object_or_404(McpServerConnector, pk=connector_id, department=depto)
    preset = connector.preset_origin
    if preset is None or not preset.oauth_nativo:
        messages.error(request, "Este conector nao usa OAuth nativo.")
        return redirect("mcp_hub:mcp_detalhe", connector_id=connector.id)

    try:
        url = _iniciar_fluxo(request, preset, depto, connector=connector)
    except oauth_nativo.OAuthNativoErro as exc:
        logger.warning("OAuth nativo: falha ao reconectar %s: %s", connector.name, exc)
        messages.error(request, str(exc))
        return redirect("mcp_hub:mcp_detalhe", connector_id=connector.id)
    except Exception:  # noqa: BLE001
        logger.exception("OAuth nativo: erro inesperado ao reconectar %s", connector.name)
        messages.error(
            request,
            "Nao foi possivel iniciar a reconexao OAuth. Tente novamente em instantes.",
        )
        return redirect("mcp_hub:mcp_detalhe", connector_id=connector.id)
    return redirect(url)


def _validar_retorno_do_provedor(request, metadados) -> None:
    """Valida parametros do retorno OAuth (erro, issuer, code) e levanta erro amigavel."""
    erro = request.GET.get("error", "").strip()
    descricao = request.GET.get("error_description", "").strip()
    if erro:
        raise oauth_nativo.OAuthNativoErro(oauth_nativo.mensagem_erro_autorizacao(erro, descricao))

    iss_recebido = request.GET.get("iss", "").strip()
    if iss_recebido and not oauth_nativo.issuer_confere(iss_recebido, metadados.issuer):
        logger.warning(
            "OAuth nativo: issuer do retorno diverge | esperado=%s recebido=%s",
            metadados.issuer,
            iss_recebido,
        )
        raise oauth_nativo.OAuthNativoErro(
            "O retorno de autorizacao veio de um emissor inesperado. Inicie a conexao novamente."
        )

    code = request.GET.get("code", "").strip()
    if not code:
        raise oauth_nativo.OAuthNativoErro(
            "O provedor nao retornou o codigo de autorizacao. Inicie a conexao novamente."
        )


@requerir_supervisor
def mcp_oauth_callback(request):
    """Retorno do provedor OAuth: valida state/issuer, troca o code e guarda o token."""
    state = request.GET.get("state", "").strip()
    pendente = _consumir_pendente(request, state) if state else None
    if not pendente:
        messages.error(
            request,
            "Sessao de autorizacao OAuth invalida ou expirada. Inicie a conexao novamente.",
        )
        return redirect("mcp_hub:mcp_lista")

    depto = departamento_do(request)
    if (
        depto is None
        or str(depto.id) != str(pendente.get("department_id"))
        or str(depto.tenant_id) != str(pendente.get("tenant_id"))
    ):
        logger.warning(
            "OAuth nativo: retorno de departamento/tenant diferente do fluxo iniciado | state=%s",
            state[:8],
        )
        messages.error(
            request,
            "A autorizacao nao pertence ao departamento atual. Inicie a conexao novamente.",
        )
        return redirect("mcp_hub:mcp_lista")

    preset = McpPreset.objects.filter(pk=pendente.get("preset_id"), oauth_nativo=True).first()
    connector = None
    connector_id = str(pendente.get("connector_id") or "").strip()
    if connector_id:
        connector = McpServerConnector.objects.filter(pk=connector_id, department=depto).first()

    try:
        metadados = oauth_nativo.MetadadosOAuth.de_dict(pendente.get("metadados") or {})
        _validar_retorno_do_provedor(request, metadados)
        if preset is None:
            raise oauth_nativo.OAuthNativoErro(
                "O preset do conector nao esta mais disponivel. Inicie a conexao novamente."
            )
        token = oauth_nativo.trocar_codigo_por_token(
            metadados,
            code=request.GET.get("code", "").strip(),
            redirect_uri=str(pendente.get("redirect_uri") or ""),
            client_id=str(pendente.get("client_id") or ""),
            code_verifier=str(pendente.get("code_verifier") or ""),
            client_secret=str(pendente.get("client_secret") or ""),
        )
        escopos_solicitados = list(pendente.get("escopos") or [])
        if not oauth_nativo.validar_escopos_concedidos(escopos_solicitados, token.scope):
            logger.warning(
                "OAuth nativo: provedor concedeu escopos alem dos solicitados | preset=%s",
                preset.nome,
            )
            raise oauth_nativo.OAuthNativoErro(
                "O provedor concedeu permissoes alem das solicitadas. Nenhuma credencial foi salva."
            )
        expiry = time.time() + token.expires_in if token.expires_in > 0 else 0.0
        compound_ref = credential_service.salvar_oauth_credentials(
            tenant_id=str(depto.tenant_id),
            preset_nome=preset.nome,
            client_id=str(pendente.get("client_id") or ""),
            client_secret=str(pendente.get("client_secret") or ""),
            access_token=token.access_token,
            refresh_token=token.refresh_token,
            token_expiry=expiry,
            provider="native",
            token_endpoint=metadados.token_endpoint,
            resource=metadados.resource,
        )

        if connector is None:
            connector = McpServerConnector.objects.filter(
                department=depto, name=preset.nome
            ).first()
        if connector is not None:
            ref_antiga = connector.api_key_vault_ref
            config = dict(connector.user_config or {})
            config.setdefault("custom_headers", {})
            connector.user_config = config
            connector.preset_origin = preset
            connector.transport_type = preset.transport_type
            connector.endpoint_url = preset.endpoint_url
            connector.is_active = True
            connector.api_key_vault_ref = compound_ref
            connector.health_status = "unknown"
            connector.last_health_check = None
            connector.save(
                update_fields=[
                    "user_config",
                    "preset_origin",
                    "transport_type",
                    "endpoint_url",
                    "is_active",
                    "api_key_vault_ref",
                    "health_status",
                    "last_health_check",
                ]
            )
            if ref_antiga and ref_antiga != compound_ref:
                credential_service.revogar_oauth_credentials(ref_antiga)
        else:
            connector = McpServerConnector.objects.create(
                tenant=depto.tenant,
                department=depto,
                name=preset.nome,
                transport_type=preset.transport_type,
                command=preset.command,
                args=preset.args,
                endpoint_url=preset.endpoint_url,
                user_config={"custom_headers": {}},
                api_key_vault_ref=compound_ref,
                preset_origin=preset,
                is_active=True,
            )
    except oauth_nativo.OAuthNativoErro as exc:
        logger.warning("OAuth nativo: falha ao concluir conexao: %s", exc)
        messages.error(request, str(exc))
        return _destino_oauth(preset, connector)
    except Exception:  # noqa: BLE001 - nao expor segredo/detalhes internos
        logger.exception(
            "OAuth nativo: erro inesperado ao concluir conexao (preset=%s)",
            preset.nome if preset is not None else "desconhecido",
        )
        messages.error(
            request,
            "Nao foi possivel concluir a autorizacao OAuth. Tente novamente.",
        )
        return _destino_oauth(preset, connector)

    emp = employee_atual(request)
    McpActivationLog.objects.create(
        employee=emp,
        preset=preset,
        connector_id=connector.id,
        metodo="oauth",
        message_text="Conexao OAuth nativa concluida",
    )
    _sync_politica_mcp(request, depto.tenant, preset_ids=[str(preset.id)])
    messages.success(
        request,
        f"MCP '{connector.name}' conectado via OAuth nativo. "
        "Use 'Testar Conexao' para verificar as ferramentas. "
        "Nenhuma consulta financeira foi feita automaticamente.",
    )
    return redirect("mcp_hub:mcp_detalhe", connector_id=connector.id)
