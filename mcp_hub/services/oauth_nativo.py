# TRACE: 008-alta-coesao-baixo-acoplamento | OAuth 2.1 nativo MCP (DCR/PKCE). | sha256:406bc663
"""OAuth 2.1 nativo para presets MCP (descoberta, DCR e PKCE)."""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from permissoes.filtro_saida import SaidaBloqueada, requisicao_egress

logger = logging.getLogger(__name__)

TIMEOUT_HTTP = 15.0
ESCOPOS_MINIMOS_PADRAO = ("agent:read",)
HOSTS_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})


class OAuthNativoErro(Exception):
    """Erro do fluxo OAuth nativo com mensagem segura para a interface."""


@dataclass(frozen=True)
class MetadadosOAuth:
    """Metadados descobertos do servidor MCP e do authorization server."""

    resource: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str
    scopes_supported: tuple[str, ...] = ()

    def para_dict(self) -> dict:
        """Serializa os metadados para guardar na sessão do fluxo pendente."""
        return {
            "resource": self.resource,
            "issuer": self.issuer,
            "authorization_endpoint": self.authorization_endpoint,
            "token_endpoint": self.token_endpoint,
            "registration_endpoint": self.registration_endpoint,
            "scopes_supported": list(self.scopes_supported),
        }

    @classmethod
    def de_dict(cls, dados: dict) -> MetadadosOAuth:
        """Reconstrói metadados previamente serializados (fail-closed)."""
        if not isinstance(dados, dict):
            raise OAuthNativoErro(
                "Metadados OAuth pendentes invalidos. Inicie a conexao novamente."
            )
        try:
            return cls(
                resource=_exigir_url_https(dados.get("resource"), "resource"),
                issuer=_exigir_url_https(dados.get("issuer"), "issuer"),
                authorization_endpoint=_exigir_url_https(
                    dados.get("authorization_endpoint"), "authorization_endpoint"
                ),
                token_endpoint=_exigir_url_https(dados.get("token_endpoint"), "token_endpoint"),
                registration_endpoint=_exigir_url_https(
                    dados.get("registration_endpoint"), "registration_endpoint"
                ),
                scopes_supported=tuple(
                    str(escopo)
                    for escopo in (dados.get("scopes_supported") or [])
                    if str(escopo).strip()
                ),
            )
        except OAuthNativoErro as exc:
            raise OAuthNativoErro(
                "Metadados OAuth pendentes invalidos. Inicie a conexao novamente."
            ) from exc


@dataclass(frozen=True)
class TokenOAuth:
    """Token OAuth retornado pelo endpoint /token."""

    access_token: str
    token_type: str = "Bearer"
    expires_in: int = 0
    refresh_token: str = ""
    scope: str = ""


def _exigir_url_https(url: object, campo: str) -> str:
    """Valida que a URL é HTTPS com host (nunca credenciais embutidas)."""
    texto = str(url or "").strip()
    partes = urlsplit(texto)
    if partes.scheme.lower() != "https" or not partes.hostname:
        raise OAuthNativoErro(f"URL insegura ou ausente em {campo} (esperado HTTPS).")
    if partes.username or partes.password:
        raise OAuthNativoErro(f"URL em {campo} nao pode conter credenciais.")
    return texto


def _validar_redirect_uri(redirect_uri: str) -> str:
    """Aceita HTTPS ou loopback HTTP (RFC 8252) como redirect_uri do Batente."""
    texto = str(redirect_uri or "").strip()
    partes = urlsplit(texto)
    if not partes.hostname or partes.username or partes.password or partes.fragment:
        raise OAuthNativoErro("URL de retorno do Batente invalida.")
    if partes.scheme.lower() == "https":
        return texto
    if partes.scheme.lower() == "http" and partes.hostname.lower() in HOSTS_LOOPBACK:
        return texto
    raise OAuthNativoErro("URL de retorno do Batente precisa usar HTTPS.")


def _mensagem_erro_provider(contexto: str, erro: str, descricao: str = "") -> str:
    """Traduz erros OAuth do provedor em mensagens amigáveis (sem dados sensíveis)."""
    if erro == "access_denied":
        return (
            "A autorizacao foi cancelada ou negada no app do provedor. "
            "Nenhuma credencial foi alterada."
        )
    if erro == "invalid_grant":
        return "O codigo de autorizacao expirou ou ja foi usado. Inicie a conexao novamente."
    if erro == "invalid_client":
        return "O cadastro do cliente OAuth foi recusado pelo provedor. Inicie a conexao novamente."
    sufixo = f" ({erro})" if erro else ""
    logger.warning(
        "OAuth nativo: erro do provedor ao %s | erro=%s descricao=%s",
        contexto,
        erro or "desconhecido",
        (descricao or "")[:200],
    )
    return f"Nao foi possivel concluir a etapa de {contexto}{sufixo}. Tente novamente."


def _json_da_resposta(resposta: httpx.Response, *, contexto: str) -> dict:
    """Extrai JSON do provedor e converte erro HTTP em OAuthNativoErro."""
    try:
        dados = resposta.json()
    except ValueError as exc:
        if resposta.status_code >= 400:
            logger.warning(
                "OAuth nativo: %s falhou com HTTP %s sem JSON", contexto, resposta.status_code
            )
            raise OAuthNativoErro(
                f"O provedor OAuth recusou a etapa de {contexto} (HTTP {resposta.status_code})."
            ) from exc
        raise OAuthNativoErro(f"Resposta invalida do provedor ao {contexto}.") from exc

    if resposta.status_code >= 400:
        erro = dados.get("error", "") if isinstance(dados, dict) else ""
        descricao = dados.get("error_description", "") if isinstance(dados, dict) else ""
        raise OAuthNativoErro(_mensagem_erro_provider(contexto, str(erro), str(descricao)))

    if not isinstance(dados, dict):
        raise OAuthNativoErro(f"Resposta invalida do provedor ao {contexto}.")
    return dados


def _http(metodo: str, url: str, **kwargs) -> httpx.Response:
    """Executa chamada HTTP do fluxo OAuth respeitando o filtro de egress."""
    try:
        return requisicao_egress(metodo, url, timeout=TIMEOUT_HTTP, **kwargs)
    except SaidaBloqueada as exc:
        logger.warning(
            "OAuth nativo: egress bloqueado para %s", urlsplit(url).hostname or "host desconhecido"
        )
        raise OAuthNativoErro("Conexao bloqueada pela politica de seguranca de rede.") from exc
    except httpx.HTTPError as exc:
        logger.warning(
            "OAuth nativo: falha de rede em %s | %s",
            urlsplit(url).hostname or "host desconhecido",
            type(exc).__name__,
        )
        raise OAuthNativoErro(
            "Nao foi possivel conectar ao provedor OAuth. Verifique a rede e tente novamente."
        ) from exc


def _urls_well_known(base_url: str, sufixo: str) -> list[str]:
    """Monta URLs candidatas de descoberta RFC 9728/8414 para o recurso."""
    partes = urlsplit(base_url)
    origem = f"{partes.scheme}://{partes.netloc}"
    caminho = partes.path.rstrip("/")
    candidatas = []
    if caminho:
        candidatas.append(f"{origem}/{sufixo}{caminho}")
    candidatas.append(f"{origem}/{sufixo}")
    return candidatas


def _buscar_metadados_json(urls: list[str], *, contexto: str) -> dict:
    """Busca o primeiro documento JSON disponível entre as URLs candidatas."""
    ultimo_erro: OAuthNativoErro | None = None
    for url in urls:
        try:
            resposta = _http("GET", url, headers={"Accept": "application/json"})
            if resposta.status_code == 404:
                continue
            return _json_da_resposta(resposta, contexto=contexto)
        except OAuthNativoErro as exc:
            ultimo_erro = exc
    if ultimo_erro is not None:
        raise ultimo_erro
    raise OAuthNativoErro(
        f"O provedor nao anunciou metadados de {contexto}. Verifique se a URL do MCP esta correta."
    )


def _mesmo_resource(a: str, b: str) -> bool:
    """Compara dois resource indicators ignorando barra final e caixa do host."""
    pa, pb = urlsplit(a), urlsplit(b)
    return (
        pa.scheme.lower() == pb.scheme.lower()
        and (pa.hostname or "").lower() == (pb.hostname or "").lower()
        and pa.port == pb.port
        and pa.path.rstrip("/") == pb.path.rstrip("/")
    )


def descobrir_metadados(resource_url: str) -> MetadadosOAuth:
    """Descobre metadados RFC 9728 (recurso) e RFC 8414 (authorization server)."""
    resource_original = _exigir_url_https(resource_url, "endpoint_url")
    protegido = _buscar_metadados_json(
        _urls_well_known(resource_original, ".well-known/oauth-protected-resource"),
        contexto="recurso protegido",
    )

    resource_anunciado = protegido.get("resource")
    if resource_anunciado:
        resource_anunciado = _exigir_url_https(resource_anunciado, "resource")
        if not _mesmo_resource(resource_anunciado, resource_original):
            raise OAuthNativoErro(
                "Os metadados OAuth do provedor anunciam um recurso diferente da URL configurada."
            )

    servidores = protegido.get("authorization_servers") or []
    if not isinstance(servidores, list) or not servidores:
        raise OAuthNativoErro("O provedor nao anunciou authorization_servers nos metadados OAuth.")
    issuer = _exigir_url_https(servidores[0], "authorization_servers")

    candidatas_as = _urls_well_known(issuer, ".well-known/oauth-authorization-server")
    candidatas_as.extend(_urls_well_known(issuer, ".well-known/openid-configuration"))
    autorizacao = _buscar_metadados_json(candidatas_as, contexto="servidor de autorizacao")

    issuer_anunciado = str(autorizacao.get("issuer") or "").strip()
    if issuer_anunciado and not issuer_confere(issuer_anunciado, issuer):
        logger.warning(
            "OAuth nativo: issuer dos metadados diverge | esperado=%s anunciado=%s",
            issuer,
            issuer_anunciado,
        )
        raise OAuthNativoErro(
            "Os metadados do servidor de autorizacao anunciam um emissor inesperado."
        )

    metadados = MetadadosOAuth(
        resource=resource_original,
        issuer=issuer,
        authorization_endpoint=_exigir_url_https(
            autorizacao.get("authorization_endpoint"), "authorization_endpoint"
        ),
        token_endpoint=_exigir_url_https(autorizacao.get("token_endpoint"), "token_endpoint"),
        registration_endpoint=_exigir_url_https(
            autorizacao.get("registration_endpoint"), "registration_endpoint"
        ),
        scopes_supported=tuple(
            str(escopo)
            for escopo in (autorizacao.get("scopes_supported") or [])
            if str(escopo).strip()
        ),
    )

    metodos_pkce = autorizacao.get("code_challenge_methods_supported")
    if metodos_pkce is not None and "S256" not in metodos_pkce:
        raise OAuthNativoErro("O provedor OAuth nao suporta PKCE S256.")

    logger.info(
        "OAuth nativo: metadados descobertos | issuer=%s | scopes=%s",
        metadados.issuer,
        ",".join(metadados.scopes_supported) or "nao anunciados",
    )
    return metadados


def escopos_padrao(metadados: MetadadosOAuth) -> list[str]:
    """Escolhe o menor escopo conhecido do provedor (princípio do menor privilégio).

    No Nubank o catálogo tem ``agent:read``, ``agent:write:payment`` e
    ``agent:admin``. A conexão padrão solicita apenas ``agent:read``; pagamentos
    e administração não são pedidos automaticamente.
    """
    if not metadados.scopes_supported:
        return []
    if "agent:read" in metadados.scopes_supported:
        return ["agent:read"]
    return []


def validar_escopos_concedidos(solicitados: list[str], concedidos: str) -> bool:
    """Garante que o provedor não concedeu escopos além dos solicitados.

    Resposta sem ``scope`` é aceita (nem todo provedor devolve o campo); quando
    presente, qualquer escopo fora do pedido é rejeitado (fail-closed).
    """
    if not concedidos or not concedidos.strip():
        return True
    pedidos = {escopo.strip() for escopo in solicitados if escopo and escopo.strip()}
    return {escopo for escopo in concedidos.split() if escopo} <= pedidos


def gerar_pkce() -> tuple[str, str]:
    """Gera par PKCE S256 (code_verifier, code_challenge)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def registrar_cliente(
    metadados: MetadadosOAuth,
    *,
    redirect_uri: str,
    escopos: list[str] | None = None,
    client_name: str = "Batente",
) -> dict[str, str]:
    """Registra o cliente publico do Batente via DCR (RFC 7591)."""
    redirect_validado = _validar_redirect_uri(redirect_uri)
    payload: dict = {
        "client_name": client_name,
        "redirect_uris": [redirect_validado],
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    if escopos:
        payload["scope"] = " ".join(escopos)

    resposta = _http(
        "POST",
        metadados.registration_endpoint,
        json=payload,
        headers={"Accept": "application/json"},
    )
    dados = _json_da_resposta(resposta, contexto="cadastro dinamico do cliente OAuth")
    client_id = str(dados.get("client_id") or "").strip()
    if not client_id:
        raise OAuthNativoErro("O provedor OAuth nao retornou client_id no cadastro dinamico.")
    logger.info("OAuth nativo: cliente DCR registrado (client_id=%s)", client_id)
    return {
        "client_id": client_id,
        "client_secret": str(dados.get("client_secret") or ""),
    }


def montar_url_autorizacao(
    metadados: MetadadosOAuth,
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    escopos: list[str] | None = None,
) -> str:
    """Monta a URL do authorization endpoint com PKCE S256 e resource indicator."""
    endpoint = _exigir_url_https(metadados.authorization_endpoint, "authorization_endpoint")
    redirect_validado = _validar_redirect_uri(redirect_uri)
    partes = urlsplit(endpoint)
    parametros = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_validado,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "resource": metadados.resource,
    }
    if escopos:
        parametros["scope"] = " ".join(escopos)
    query_original = parse_qsl(partes.query, keep_blank_values=True)
    query = urlencode([*query_original, *parametros.items()])
    return urlunsplit((partes.scheme, partes.netloc, partes.path, query, ""))


def trocar_codigo_por_token(
    metadados: MetadadosOAuth,
    *,
    code: str,
    redirect_uri: str,
    client_id: str,
    code_verifier: str,
    client_secret: str = "",
) -> TokenOAuth:
    """Troca o authorization code por access token no backend (PKCE + resource)."""
    if not code or not client_id or not code_verifier:
        raise OAuthNativoErro("Dados de autorizacao incompletos. Inicie a conexao novamente.")
    endpoint = _exigir_url_https(metadados.token_endpoint, "token_endpoint")
    redirect_validado = _validar_redirect_uri(redirect_uri)
    formulario = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_validado,
        "client_id": client_id,
        "code_verifier": code_verifier,
        "resource": metadados.resource,
    }
    if client_secret:
        formulario["client_secret"] = client_secret

    resposta = _http(
        "POST",
        endpoint,
        data=formulario,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    dados = _json_da_resposta(resposta, contexto="troca do codigo por token")

    access_token = str(dados.get("access_token") or "").strip()
    if not access_token:
        raise OAuthNativoErro("O provedor OAuth nao retornou access_token.")
    token_type = str(dados.get("token_type") or "Bearer").strip() or "Bearer"
    if token_type.lower() != "bearer":
        raise OAuthNativoErro("O provedor OAuth retornou um tipo de token nao suportado.")

    try:
        expires_in = int(float(dados.get("expires_in") or 0))
    except (TypeError, ValueError):
        expires_in = 0

    logger.info("OAuth nativo: token obtido com sucesso (expires_in=%s)", expires_in)
    return TokenOAuth(
        access_token=access_token,
        token_type="Bearer",
        expires_in=max(expires_in, 0),
        refresh_token=str(dados.get("refresh_token") or ""),
        scope=str(dados.get("scope") or ""),
    )


def issuer_confere(iss_recebido: str, issuer_esperado: str) -> bool:
    """Compara o ``iss`` retornado pelo provedor (RFC 9207) com o anunciado.

    Ignora apenas barra final; qualquer divergencia de esquema, host ou
    caminho e tratada como emissor inesperado (fail-closed).
    """
    recebido = str(iss_recebido or "").strip().rstrip("/")
    esperado = str(issuer_esperado or "").strip().rstrip("/")
    if not recebido or not esperado:
        return False
    return recebido == esperado


def mensagem_erro_autorizacao(erro: str, descricao: str = "") -> str:
    """Mensagem amigável para erro retornado no redirect de autorização."""
    erro_normalizado = str(erro or "").strip()
    if erro_normalizado == "access_denied":
        return (
            "A autorizacao foi cancelada ou negada no app do provedor. "
            "Nenhuma credencial foi alterada."
        )
    if erro_normalizado:
        logger.info(
            "OAuth nativo: autorizacao retornou erro=%s descricao=%s",
            erro_normalizado,
            (descricao or "")[:200],
        )
    return "Nao foi possivel concluir a autorizacao no provedor OAuth. Inicie a conexao novamente."
