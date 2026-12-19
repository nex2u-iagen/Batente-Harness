# TRACE: 008-alta-coesao-baixo-acoplamento | Models do app de auditoria. | sha256:8b792517
"""Models do app de auditoria.

SessionIO: registro de input/output por turno de sessao de agente.
Usado para rastrear raciocinio, decisoes e comunicacao completa.
"""

import uuid

from django.conf import settings
from django.db import models


class SessionIO(models.Model):
    """Registro de entrada/saida por turno de uma sessao de agente.

    Captura o input do usuario, output do agente, raciocinio intermediario
    e decisoes de gate ao longo da execucao.
    """

    PAPEL_CHOICES = [
        ("input", "Input do usuario"),
        ("output", "Output do agente"),
        ("intermediate", "Raciocinio intermediario"),
        ("gate_input", "Entrada de gate"),
        ("gate_output", "Decisao de gate"),
    ]

    session = models.ForeignKey(
        "agente_runtime.AgentSession",
        on_delete=models.CASCADE,
        related_name="ios",
        help_text="Sessao de execucao do agente.",
    )
    turno = models.PositiveIntegerField(
        help_text="Numero do turno de execucao.",
    )
    papel = models.CharField(
        max_length=20,
        choices=PAPEL_CHOICES,
        help_text="Tipo de registro: input, output, intermediate, gate_input, gate_output.",
    )
    conteudo = models.TextField(
        help_text="Texto do input, output ou raciocinio.",
    )
    metadata = models.JSONField(
        default=dict,
        blank=True,
        help_text="Metadados: modelo, tokens, duracao_ms, reasoning, etc.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["session", "turno", "papel"]
        indexes = [
            models.Index(fields=["session", "turno"]),
            models.Index(fields=["papel", "created_at"]),
        ]
        verbose_name = "IO de Sessao"
        verbose_name_plural = "IOs de Sessao"

    def __str__(self):
        return f"[{self.get_papel_display()}] Turno {self.turno} - {self.session_id}"


class TransacaoFinanceira(models.Model):
    """Trilha auditavel de toda movimentacao de dinheiro proposta por agente.

    Criada quando uma ferramenta financeira e chamada (ex.: MCP Nubank),
    atualizada na decisao humana (aprovada/rejeitada) e no resultado real
    da execucao. O aprovador e os dados de destinatario/valor ficam
    persistidos para conferencia em auditoria e observabilidade.
    """

    STATUS = (
        ("aguardando_aprovacao", "Aguardando aprovacao humana"),
        ("aprovada", "Aprovada pelo humano"),
        ("rejeitada", "Rejeitada pelo humano"),
        ("executada", "Executada"),
        ("falha", "Falhou"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        "multi_tenant.Tenant",
        on_delete=models.PROTECT,
        related_name="transacoes_financeiras",
        verbose_name="Tenant",
    )
    department = models.ForeignKey(
        "multi_tenant.Department",
        on_delete=models.PROTECT,
        related_name="transacoes_financeiras",
        verbose_name="Departamento",
    )
    session = models.ForeignKey(
        "agente_runtime.AgentSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transacoes_financeiras",
        verbose_name="Sessao do agente",
    )
    execution_request = models.ForeignKey(
        "multi_tenant.ExecutionRequest",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transacoes_financeiras",
        verbose_name="Pedido de execucao",
    )
    connector = models.ForeignKey(
        "mcp_hub.McpServerConnector",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transacoes_financeiras",
        verbose_name="Conector MCP",
    )
    preset = models.ForeignKey(
        "mcp_hub.McpPreset",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transacoes_financeiras",
        verbose_name="Preset MCP",
    )
    ferramenta = models.CharField("Ferramenta", max_length=200)
    operacao = models.CharField("Operacao", max_length=60)
    valor = models.DecimalField("Valor", max_digits=16, decimal_places=2, null=True, blank=True)
    moeda = models.CharField("Moeda", max_length=10, default="BRL")
    destinatario_nome = models.CharField("Destinatario", max_length=200, blank=True)
    destinatario_documento = models.CharField(
        "Documento do destinatario", max_length=40, blank=True
    )
    destinatario_chave = models.CharField("Chave/conta do destinatario", max_length=255, blank=True)
    descricao = models.TextField("Descricao", blank=True)
    payload_proposto = models.JSONField("Payload proposto (sanitizado)", default=dict, blank=True)
    status = models.CharField(
        "Status", max_length=30, choices=STATUS, default="aguardando_aprovacao"
    )
    aprovador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transacoes_financeiras_aprovadas",
        verbose_name="Aprovador",
    )
    aprovado_em = models.DateTimeField("Decidida em", null=True, blank=True)
    motivo_decisao = models.TextField("Motivo da decisao", blank=True)
    resultado_resumo = models.TextField("Resumo do resultado", blank=True)
    protocolo_externo = models.CharField("Protocolo externo", max_length=120, blank=True)
    created_at = models.DateTimeField("Criada em", auto_now_add=True)
    updated_at = models.DateTimeField("Atualizada em", auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Transacao financeira"
        verbose_name_plural = "Transacoes financeiras"
        indexes = [
            models.Index(fields=["tenant", "status"], name="transfin_tenant_status_idx"),
            models.Index(fields=["session", "created_at"], name="transfin_session_idx"),
        ]

    def __str__(self):
        return f"{self.operacao} {self.valor or '?'} {self.moeda} / {self.status}"
