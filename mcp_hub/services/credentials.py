# TRACE: 008-alta-coesao-baixo-acoplamento | Servico de credenciais MCP via Vault. | sha256:19f459c6
"""Servico de credenciais MCP via Vault.

Encapsula o Vault existente (billing_byok.services.vault) para gerenciar
credenciais MCP de forma segura. Cada credencial e armazenada como um
segredo no Vault, com referencia no campo api_key_vault_ref do connector.

Suporta dois modos:
- API key simples (STDIO/SSE): um unico vault ref
- OAuth 2.0 (STREAMABLE_HTTP): vault ref composto com JSON dos campos OAuth
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime

import httpx

from billing_byok.services.vault import (
    VaultIndisponivel,
    VaultRefInvalida,
    obter_adaptador_vault,
)
from permissoes.filtro_saida import SaidaBloqueada, requisicao_egress

logger = logging.getLogger(__name__)

GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
MICROSOFT_TOKEN_ENDPOINT = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"


def _parse_vault_refs(compound_ref: str) -> dict[str, str]:
    """Parse vault ref composto JSON em dict de refs individuais."""
    if not compound_ref:
        return {}
    try:
        data = json.loads(compound_ref)
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, TypeError):
        pass
    return {}


def _build_vault_refs(refs: dict[str, str]) -> str:
    """Serializa dict de vault refs em JSON string."""
    return json.dumps(refs)


class McpCredentialService:
    """Gerencia credenciais MCP de forma segura via Vault."""

    def salvar_credencial(
        self, tenant_id: str, preset_nome: str, campo_nome: str, valor: str
    ) -> str:
        """Salva uma credencial no Vault e retorna a referencia.

        Fail-closed: sem Vault configurado (``VAULT_MODE`` vazio) não há
        onde gravar o segredo — falha alto em vez de AttributeError.
        """
        vault = obter_adaptador_vault()
        if vault is None:
            raise VaultIndisponivel(
                "VAULT_MODE vazio: não há Vault para gravar credenciais. "
                "Configure VAULT_MODE=mock (dev) ou hashicorp (produção)."
            )
        vault_ref = vault.set_secret(tenant_id, f"mcp_{preset_nome}_{campo_nome}", valor)
        logger.info(
            "Credencial salva no Vault: tenant=%s preset=%s campo=%s",
            tenant_id,
            preset_nome,
            campo_nome,
        )
        return vault_ref

    def obter_credencial(self, vault_ref: str) -> str:
        """Recupera o valor da credencial do Vault."""
        vault = obter_adaptador_vault()
        return vault.get_secret(vault_ref)

    def rotacionar_credencial(self, vault_ref: str, nova_key: str) -> None:
        """Atualiza a credencial no Vault."""
        vault = obter_adaptador_vault()
        vault.rotate_secret(vault_ref, nova_key)
        logger.info("Credencial rotacionada: ref=%s", vault_ref)

    def revogar_credencial(self, vault_ref: str) -> None:
        """Revoga/deleta a credencial do Vault."""
        vault = obter_adaptador_vault()
        vault.revoke_secret(vault_ref)
        logger.info("Credencial revogada: ref=%s", vault_ref)

    # ── OAuth 2.0 helpers ──────────────────────────────────────────────

    def salvar_oauth_credentials(
        self,
        tenant_id: str,
        preset_nome: str,
        client_id: str,
        client_secret: str,
        access_token: str,
        refresh_token: str = "",
        token_expiry: float = 0.0,
        provider: str = "",
        token_endpoint: str = "",
        resource: str = "",
    ) -> str:
        """Salva os campos OAuth no Vault e retorna ref composta JSON.

        O campo api_key_vault_ref do connector armazena:
        {"client_id":"vault:ref", "client_secret":"vault:ref",
         "access_token":"vault:ref", "refresh_token":"vault:ref",
         "token_expiry":"vault:ref", "oauth_provider":"vault:ref"}

        ``provider`` identifica o fluxo (ex.: ``native`` para OAuth nativo com
        DCR). Sem ele, tokens expirados de provedores sem refresh seriam
        enviados ao endpoint de refresh do Google por engano.
        """
        refs: dict[str, str] = {}
        fields = {
            "client_id": client_id,
            "client_secret": client_secret,
            "access_token": access_token,
            "refresh_token": refresh_token,
        }
        for name, value in fields.items():
            if value:
                refs[name] = self.salvar_credencial(tenant_id, preset_nome, name, value)

        # token_expiry como string ISO
        if token_expiry > 0:
            expiry_str = datetime.fromtimestamp(token_expiry, tz=UTC).isoformat()
            refs["token_expiry"] = self.salvar_credencial(
                tenant_id, preset_nome, "token_expiry", expiry_str
            )

        if provider:
            refs["oauth_provider"] = self.salvar_credencial(
                tenant_id, preset_nome, "oauth_provider", provider
            )
        if token_endpoint:
            refs["token_endpoint"] = self.salvar_credencial(
                tenant_id, preset_nome, "token_endpoint", token_endpoint
            )
        if resource:
            refs["resource"] = self.salvar_credencial(tenant_id, preset_nome, "resource", resource)

        compound = _build_vault_refs(refs)
        logger.info(
            "OAuth credentials salvas: tenant=%s preset=%s campos=%s",
            tenant_id,
            preset_nome,
            list(refs.keys()),
        )
        return compound

    def revogar_oauth_credentials(self, compound_ref: str) -> None:
        """Revoga (best-effort) todas as referencias de um vault ref composto.

        Usado ao reconectar OAuth nativo para nao deixar tokens antigos
        orfaos no Vault. Falhas sao logadas sem interromper o fluxo.
        """
        refs = _parse_vault_refs(compound_ref)
        for nome, vref in refs.items():
            if not vref:
                continue
            try:
                self.revogar_credencial(vref)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Falha ao revogar credencial OAuth antiga (%s): %s", nome, exc)

    def obter_oauth_credentials(self, compound_ref: str) -> dict[str, str]:
        """Recupera campos OAuth do vault ref composto."""
        refs = _parse_vault_refs(compound_ref)
        if not refs:
            return {}
        vault = None
        result: dict[str, str] = {}
        for name, vref in refs.items():
            try:
                if vault is None:
                    vault = obter_adaptador_vault()
                result[name] = vault.get_secret(vref)
            except (VaultRefInvalida, Exception) as exc:
                logger.warning("Falha ao obter campo OAuth %s: %s", name, exc)
                result[name] = ""
        return result

    def _token_expiry_epoch(self, compound_ref: str, creds: dict[str, str] | None = None) -> float:
        """Retorna token_expiry como epoch float, ou 0 se ausente."""
        if creds is None:
            creds = self.obter_oauth_credentials(compound_ref)
        expiry_str = creds.get("token_expiry", "")
        if not expiry_str:
            return 0.0
        try:
            dt = datetime.fromisoformat(expiry_str)
            return dt.timestamp()
        except (ValueError, TypeError):
            return 0.0

    def _refresh_google_token(
        self, compound_ref: str, creds: dict[str, str] | None = None
    ) -> str | None:
        """Usa refresh_token para obter novo access_token do Google.

        Retorna novo access_token ou None se falhar.
        """
        if creds is None:
            creds = self.obter_oauth_credentials(compound_ref)
        client_id = creds.get("client_id", "")
        client_secret = creds.get("client_secret", "")
        refresh_token = creds.get("refresh_token", "")

        if not all([client_id, client_secret, refresh_token]):
            logger.warning("Google refresh impossivel: campos incompletos")
            return None

        try:
            resp = requisicao_egress(
                "POST",
                GOOGLE_TOKEN_ENDPOINT,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            data = resp.json()
            new_access_token = data.get("access_token", "")
            expires_in = data.get("expires_in", 3600)

            if not new_access_token:
                logger.warning("Google refresh retornou access_token vazio")
                return None

            self._salvar_novo_token(compound_ref, new_access_token, expires_in)
            logger.info("Google token refreshed: expira em %ds", expires_in)
            return new_access_token

        except httpx.HTTPStatusError as exc:
            logger.error(
                "Google refresh falhou HTTP %s: %s",
                exc.response.status_code,
                exc.response.text[:200],
            )
            return None
        except Exception as exc:
            logger.error("Google refresh falhou: %s", exc)
            return None

    def _refresh_microsoft_token(
        self, compound_ref: str, creds: dict[str, str] | None = None
    ) -> str | None:
        """Usa refresh_token para obter novo access_token do Microsoft Entra ID.

        Retorna novo access_token ou None se falhar.
        """
        if creds is None:
            creds = self.obter_oauth_credentials(compound_ref)
        tenant_id = creds.get("tenant_id", "")
        client_id = creds.get("client_id", "")
        client_secret = creds.get("client_secret", "")
        refresh_token = creds.get("refresh_token", "")

        if not all([tenant_id, client_id, client_secret, refresh_token]):
            logger.warning("Microsoft refresh impossivel: campos incompletos")
            return None

        token_url = MICROSOFT_TOKEN_ENDPOINT.format(tenant_id=tenant_id)

        try:
            resp = requisicao_egress(
                "POST",
                token_url,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                    "scope": "https://graph.microsoft.com/.default",
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            data = resp.json()
            new_access_token = data.get("access_token", "")
            expires_in = data.get("expires_in", 3600)

            if not new_access_token:
                logger.warning("Microsoft refresh retornou access_token vazio")
                return None

            self._salvar_novo_token(compound_ref, new_access_token, expires_in)
            logger.info("Microsoft token refreshed: expira em %ds", expires_in)
            return new_access_token

        except httpx.HTTPStatusError as exc:
            logger.error(
                "Microsoft refresh falhou HTTP %s: %s",
                exc.response.status_code,
                exc.response.text[:200],
            )
            return None
        except Exception as exc:
            logger.error("Microsoft refresh falhou: %s", exc)
            return None

    def _refresh_native_token(
        self, compound_ref: str, creds: dict[str, str] | None = None
    ) -> str | None:
        """Renova access_token do OAuth nativo (RFC 6749 + RFC 8707).

        Envia ``resource`` no refresh (token amarrado ao recurso, nunca
        reutilizado em outro servidor) e valida o egress do token endpoint.
        Sem ``refresh_token``/``token_endpoint``/``resource`` salvos, falha
        fechado e devolve None (a UI pede Reconectar).
        """
        if creds is None:
            creds = self.obter_oauth_credentials(compound_ref)
        client_id = creds.get("client_id", "")
        refresh_token = creds.get("refresh_token", "")
        token_endpoint = creds.get("token_endpoint", "")
        resource = creds.get("resource", "")

        if not all([client_id, refresh_token, token_endpoint, resource]):
            logger.warning("Refresh OAuth nativo indisponivel: reconecte a integracao no MCP Hub")
            return None

        try:
            resp = requisicao_egress(
                "POST",
                token_endpoint,
                data={
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "refresh_token": refresh_token,
                    "resource": resource,
                },
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            data = resp.json()
            new_access_token = str(data.get("access_token") or "").strip()
            if not new_access_token:
                logger.warning("Refresh OAuth nativo retornou access_token vazio")
                return None
            try:
                expires_in = int(float(data.get("expires_in") or 3600))
            except (TypeError, ValueError):
                expires_in = 3600
            self._salvar_novo_token(
                compound_ref,
                new_access_token,
                expires_in,
                new_refresh_token=str(data.get("refresh_token") or "").strip(),
            )
            logger.info("Token OAuth nativo renovado: expira em %ds", expires_in)
            return new_access_token
        except SaidaBloqueada:
            logger.warning("Refresh OAuth nativo bloqueado pelo filtro de egress")
            return None
        except httpx.HTTPStatusError as exc:
            logger.error(
                "Refresh OAuth nativo falhou HTTP %s",
                exc.response.status_code,
            )
            return None
        except Exception as exc:  # noqa: BLE001
            logger.error("Refresh OAuth nativo falhou: %s", type(exc).__name__)
            return None

    def _salvar_novo_token(
        self,
        compound_ref: str,
        new_access_token: str,
        expires_in: int,
        *,
        new_refresh_token: str = "",
    ) -> None:
        """Salva novo access_token e atualiza expiry no Vault."""
        refs = _parse_vault_refs(compound_ref)
        vault = obter_adaptador_vault()

        if "access_token" in refs:
            vault.rotate_secret(refs["access_token"], new_access_token)
        else:
            refs["access_token"] = self.salvar_credencial(
                _extract_tenant(compound_ref), "oauth", "access_token", new_access_token
            )

        if new_refresh_token:
            if "refresh_token" in refs:
                vault.rotate_secret(refs["refresh_token"], new_refresh_token)
            else:
                refs["refresh_token"] = self.salvar_credencial(
                    _extract_tenant(compound_ref), "oauth", "refresh_token", new_refresh_token
                )

        new_expiry = time.time() + expires_in
        expiry_str = datetime.fromtimestamp(new_expiry, tz=UTC).isoformat()
        if "token_expiry" in refs:
            vault.rotate_secret(refs["token_expiry"], expiry_str)
        else:
            refs["token_expiry"] = self.salvar_credencial(
                _extract_tenant(compound_ref), "oauth", "token_expiry", expiry_str
            )

    def _detect_provider(self, compound_ref: str, creds: dict[str, str] | None = None) -> str:
        """Detecta o provider OAuth (native, google ou microsoft)."""
        if creds is None:
            creds = self.obter_oauth_credentials(compound_ref)
        provider = str(creds.get("oauth_provider") or "").strip().lower()
        if provider:
            return provider
        if "tenant_id" in creds:
            return "microsoft"
        if "client_id" in creds:
            # Se client_id contém .apps.googleusercontent.com, e Google
            client_id = creds.get("client_id", "")
            if "googleusercontent.com" in client_id:
                return "google"
        # Se tem refresh_token e tenant_id, e Microsoft
        if creds.get("tenant_id"):
            return "microsoft"
        return "google"

    def obter_access_token(self, compound_ref: str) -> str:
        """Retorna access_token valido, fazendo refresh se necessario.

        Se o token esta expirado (ou expira em <60s), tenta refresh.
        Detecta automaticamente o provider (native, Google ou Microsoft).
        """
        creds = self.obter_oauth_credentials(compound_ref)
        access_token = creds.get("access_token", "")
        if not access_token:
            return ""

        expiry = self._token_expiry_epoch(compound_ref, creds)
        agora = time.time()

        # Refresh se expirado ou expira em menos de 60 segundos
        if expiry > 0 and (expiry - agora) < 60:
            provider = self._detect_provider(compound_ref, creds)
            if provider == "native":
                # OAuth nativo: se o provedor emitiu refresh_token + token_endpoint
                # + resource, renova com resource (RFC 8707); caso contrario pede
                # Reconectar em vez de mandar token expirado ou tentar outro provedor.
                refreshed = self._refresh_native_token(compound_ref, creds)
                if refreshed:
                    return refreshed
                logger.warning("Token OAuth nativo expirado: reconecte a integracao no MCP Hub")
                return ""
            logger.info("Token expirando, fazendo refresh (provider=%s)...", provider)
            if provider == "microsoft":
                refreshed = self._refresh_microsoft_token(compound_ref, creds)
            elif provider == "google":
                refreshed = self._refresh_google_token(compound_ref, creds)
            else:
                logger.warning("Provider OAuth desconhecido: refresh bloqueado (fail-closed)")
                refreshed = None
            if refreshed:
                return refreshed
            logger.warning("Refresh falhou, usando token existente")

        return access_token

    def obter_auth_headers(self, connector) -> dict[str, str]:
        """Retorna headers de autenticacao para Streamable HTTP.

        Para connectors STREAMABLE_HTTP, retorna {"Authorization": "Bearer <token>"}.
        Para outros transportes, retorna dict vazio (auth via env var).
        """
        if connector.transport_type != "STREAMABLE_HTTP":
            return {}
        if not connector.api_key_vault_ref:
            return {}

        token = self.obter_access_token(connector.api_key_vault_ref)
        if not token:
            return {}
        return {"Authorization": f"Bearer {token}"}

    def resolver_endpoint_url(self, connector) -> str:
        """Resolve placeholders na endpoint_url (ex: {tenant_id}).

        Para M365, substitui {tenant_id} pelo valor real do vault.
        """
        url = connector.endpoint_url or ""
        if "{tenant_id}" not in url:
            return url
        creds = self.obter_oauth_credentials(connector.api_key_vault_ref)
        tenant_id = creds.get("tenant_id", "")
        if tenant_id:
            return url.replace("{tenant_id}", tenant_id)
        return url

    # ── Metodos existentes (STDIO/SSE) ────────────────────────────────

    def injetar_env_vars(self, connector) -> dict[str, str]:
        """Injeta variaveis de ambiente para a sessao MCP.

        Recupera a API key do Vault e retorna como dict para injecao
        no processo STDIO ou cabecalho SSE.
        """
        if not connector.api_key_vault_ref:
            return {}
        try:
            valor = self.obter_credencial(connector.api_key_vault_ref)
            env_var = (
                connector.preset_origin.api_key_env_var if connector.preset_origin else "API_KEY"
            )
            return {env_var: valor}
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao injetar env vars para %s: %s", connector.name, exc)
            return {}

    def mascarar_credencial(self, vault_ref: str) -> str:
        """Retorna versao mascarada da credencial para exibicao na UI."""
        if not vault_ref:
            return ""
        try:
            valor = self.obter_credencial(vault_ref)
            if len(valor) <= 8:
                return "*" * len(valor)
            return f"{valor[:4]}...{valor[-4:]}"
        except Exception:  # noqa: BLE001
            return "***"


def _extract_tenant(compound_ref: str) -> str:
    """Extrai tenant_id de um vault ref para uso interno."""
    refs = _parse_vault_refs(compound_ref)
    for vref in refs.values():
        if vref and ":" in vref:
            return vref.split(":")[0]
    return "unknown"


# Instancia singleton
credential_service = McpCredentialService()
