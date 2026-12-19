# TRACE: 008-alta-coesao-baixo-acoplamento | McpPreset, McpServerConnector | sha256:69eb192d
"""Models do MCP Hub — Marketplace de conectores MCP."""

import socket
import uuid

from django.core.exceptions import ValidationError
from django.db import models

from multi_tenant.models import Department, Employee, Tenant


class McpPreset(models.Model):
    """Template pre-configurado de servidor MCP para instalacao rapida."""

    CATEGORIAS = (
        ("email", "Email e Calendar"),
        ("docs", "Planilhas e Documentos"),
        ("messaging", "Mensageria"),
        ("gestao", "Gestao de Projetos"),
        ("code", "Controle de Versao"),
        ("financeiro", "Financeiro"),
        ("crm", "CRM"),
        ("busca", "Busca Web"),
        ("dados", "Banco de Dados"),
        ("infra", "Infraestrutura"),
        ("monitor", "Monitoramento"),
        ("fiscal", "Fiscal e Tributario (BR)"),
        ("juridico", "Juridico (BR)"),
        ("agro", "Agronegocio (BR)"),
        ("outros", "Outros"),
    )

    TRANSPORTE = (
        ("STDIO", "STDIO (processo local)"),
        ("SSE", "SSE (HTTP remoto)"),
        ("STREAMABLE_HTTP", "Streamable HTTP (OAuth)"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nome = models.CharField("Nome", max_length=200)
    descricao = models.CharField("Descricao", max_length=500, blank=True)
    categoria = models.CharField("Categoria", max_length=20, choices=CATEGORIAS)
    transport_type = models.CharField("Transporte", max_length=20, choices=TRANSPORTE)
    command = models.CharField("Comando (STDIO)", max_length=255, blank=True)
    args = models.JSONField("Argumentos", default=list, blank=True)
    endpoint_url = models.URLField("URL do endpoint (SSE)", blank=True)
    icon = models.CharField("Icone (emoji)", max_length=10, blank=True, default="plug")
    requires_api_key = models.BooleanField("Requer API key", default=False)
    api_key_env_var = models.CharField(
        "Variavel de ambiente da API key", max_length=100, blank=True
    )
    config_fields = models.JSONField(
        "Campos de configuracao",
        default=list,
        blank=True,
        help_text=(
            "Lista de campos para ativação dinâmica. "
            'Ex: [{"name": "api_key", "label": "Chave da API", "type": "password", "required": true}]'
        ),
    )
    is_active = models.BooleanField("Ativo", default=True)
    is_system_base = models.BooleanField(
        "Base do sistema",
        default=False,
        help_text=(
            "Presets marcados como base do sistema sao instalados "
            "automaticamente para todos os tenants (ativa ao criar tenant)."
        ),
    )
    oauth_nativo = models.BooleanField(
        "OAuth nativo (DCR + PKCE)",
        default=False,
        help_text=(
            "Preset conecta via OAuth 2.1 nativo do provedor: descoberta automatica "
            "(RFC 9728/8414), cadastro dinamico de cliente (DCR) e PKCE S256. "
            "Nao usa config_fields manuais; a autorizacao ocorre no app do provedor."
        ),
    )

    class Meta:
        verbose_name = "Preset MCP"
        verbose_name_plural = "Presets MCP"
        ordering = ["categoria", "nome"]

    def __str__(self):
        return self.nome


class McpServerConnector(models.Model):
    """Conexao a um servidor MCP externo configurada pelo supervisor."""

    TRANSPORTE = (
        ("STDIO", "STDIO (processo local)"),
        ("SSE", "SSE (HTTP remoto)"),
        ("STREAMABLE_HTTP", "Streamable HTTP (OAuth)"),
    )

    HEALTH_STATUS = (
        ("unknown", "Nao testado"),
        ("healthy", "Conectado"),
        ("error", "Erro"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="mcp_connectors",
        verbose_name="Tenant",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="mcp_connectors",
        verbose_name="Departamento",
    )
    name = models.CharField("Nome do servidor", max_length=200)
    transport_type = models.CharField("Transporte", max_length=20, choices=TRANSPORTE)
    command = models.CharField("Comando (STDIO)", max_length=255, blank=True)
    args = models.JSONField("Argumentos", default=list, blank=True)
    endpoint_url = models.URLField("URL do endpoint (SSE)", blank=True)
    user_config = models.JSONField(
        "Configuracoes do usuario",
        default=dict,
        blank=True,
        help_text="Valores preenchidos pelo usuario na ativacao (campos nao-secretos)",
    )
    api_key_vault_ref = models.CharField(
        "Referencia Vault da API Key",
        max_length=255,
        blank=True,
        help_text="Referencia segura no Vault para a API key",
    )
    preset_origin = models.ForeignKey(
        McpPreset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="instalacoes",
        verbose_name="Preset de origem",
        help_text="Preset que originou esta instalacao (para rastreabilidade)",
    )
    health_status = models.CharField(
        "Status de saude",
        max_length=10,
        choices=HEALTH_STATUS,
        default="unknown",
    )
    last_health_check = models.DateTimeField(
        "Ultimo health check",
        null=True,
        blank=True,
    )
    # ── Health check automático e circuit breaker ───────────────────────
    health_check_interval_s = models.PositiveIntegerField(
        "Intervalo de health check (s)",
        default=300,
        help_text="Intervalo em segundos entre health checks automáticos.",
    )
    consecutive_failures = models.PositiveIntegerField(
        "Falhas consecutivas",
        default=0,
    )
    circuit_breaker_aberto_em = models.DateTimeField(
        "Circuit breaker aberto em",
        null=True,
        blank=True,
        help_text="Quando preenchido, operações são bloqueadas até este horário.",
    )
    latency_media_ms = models.PositiveIntegerField(
        "Latência média (ms)",
        default=0,
        help_text="Latência média das últimas verificações de saúde.",
    )
    is_active = models.BooleanField("Ativo", default=True)

    class Meta:
        verbose_name = "Servidor MCP"
        verbose_name_plural = "Servidores MCP"

    def clean(self):
        """Validação de campo único: endpoint_url deve resolver DNS (SSE/HTTP).

        Para transportes SSE e STREAMABLE_HTTP, o hostname do endpoint_url
        deve resolver via DNS antes de gravar. Isso evita conectores com
        endereços inalcançáveis que falhariam em tempo de execução do agente.
        STDIO não usa endpoint_url e fica isento.
        """
        super().clean()
        transporte = self.transport_type
        endpoint = (self.endpoint_url or "").strip()

        if transporte in ("SSE", "STREAMABLE_HTTP") and endpoint:
            # Extrai hostname da URL (formato: esquema://host[:porta]/caminho)
            try:
                sem_esquema = endpoint.split("://", 1)[-1]
                hostname = sem_esquema.split("/", 1)[0].split(":", 1)[0]
            except (IndexError, AttributeError):
                raise ValidationError({"endpoint_url": f"URL inválida: {endpoint}"}) from None
            if not hostname:
                raise ValidationError(
                    {"endpoint_url": f"Hostname não informado na URL: {endpoint}"}
                ) from None
            try:
                socket.gethostbyname(hostname)
            except OSError as exc:
                raise ValidationError(
                    {"endpoint_url": (f"Hostname '{hostname}' não resolve via DNS: {exc}")}
                ) from exc

    def __str__(self):
        return f"{self.department.name} / {self.name}"


class McpActivationLog(models.Model):
    """Registro de ativacoes de MCP para rastreabilidade."""

    METODOS = (
        ("wizard", "Wizard manual"),
        ("copilot", "Copilot LLM"),
        ("desinstalar", "Desinstalacao"),
        ("oauth", "Conexao OAuth nativa"),
    )

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mcp_activation_logs",
        verbose_name="Funcionario",
    )
    preset = models.ForeignKey(
        McpPreset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activation_logs",
        verbose_name="Preset",
    )
    connector_id = models.UUIDField("Connector ID", null=True, blank=True)
    metodo = models.CharField("Metodo", max_length=20, choices=METODOS)
    message_text = models.TextField(
        "Mensagem do usuario",
        blank=True,
        help_text="Mensagem natural digitada no copilot (vazio se wizard)",
    )
    created_at = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        verbose_name = "Log de ativacao MCP"
        verbose_name_plural = "Logs de ativacao MCP"
        indexes = [
            models.Index(fields=["preset", "metodo"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"{self.get_metodo_display()} {self.preset} em {self.created_at}"
