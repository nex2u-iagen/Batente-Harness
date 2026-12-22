# TRACE: 008-alta-coesao-baixo-acoplamento | Modelos da interface no-code. | sha256:c4aa4e8a
"""Modelos da interface no-code."""

import uuid

from django.contrib.auth.models import User
from django.db import models

from agente_runtime.models import AgentSession
from multi_tenant.models import Employee


class ApprovalRequest(models.Model):
    """Pedido de aprovação humana de uma ação mutável do agente."""

    STATUS = (
        ("PENDING", "Pendente"),
        ("APPROVED", "Aprovada"),
        ("EDITED", "Editada"),
        ("REJECTED", "Rejeitada"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        AgentSession, on_delete=models.CASCADE, related_name="approvals", verbose_name="Sessão"
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="approval_requests",
        verbose_name="Funcionário",
    )
    action_description = models.CharField("Descrição da ação", max_length=255)
    proposed_payload = models.JSONField("Payload proposto", default=dict)
    status = models.CharField("Status", max_length=20, choices=STATUS, default="PENDING")
    edited_payload = models.JSONField("Payload editado", default=dict, blank=True)
    rejection_feedback = models.TextField("Feedback de rejeição", blank=True)
    decided_at = models.DateTimeField("Decidida em", null=True, blank=True)

    class Meta:
        verbose_name = "Pedido de aprovação"
        verbose_name_plural = "Pedidos de aprovação"
        indexes = [
            models.Index(fields=["employee", "status"]),
        ]

    def __str__(self):
        return f"{self.action_description} / {self.get_status_display()}"


class PoliticaIA(models.Model):
    """Política de IA por tenant — regras de uso de LLM, agentes, tools, A2A,
    plugins e skills, alinhada a ISO 42001, PL 2338 e LGPD.

    Princípio de menor privilégio: tudo começa desabilitado/vazio. O
    administrador do tenant opta explicitamente por cada provedor, tool,
    categoria e categoria de ação. Sem política ativa, o agente opera em
    fail-closed (nada externo, nada mutável sem aprovação).
    """

    AUTONOMIA_CHOICES = (
        ("leitura_apenas", "Leitura apenas (sem tools mutáveis)"),
        ("aprovacao_humana", "Aprovação humana para ações mutáveis"),
        ("autonomo_limite", "Autônomo dentro de limites da política"),
    )

    NIVEL_RISCO_CHOICES = (
        ("baixo", "Baixo"),
        ("medio", "Médio"),
        ("alto", "Alto"),
        ("critico", "Crítico"),
    )

    CLASSIFICACAO_SEGURANCA_CHOICES = (
        ("baixo", "Baixo"),
        ("medio", "Médio"),
        ("alto", "Alto"),
        ("critico", "Crítico"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        "multi_tenant.Tenant",
        on_delete=models.CASCADE,
        related_name="politicas_ia",
        verbose_name="Tenant",
        help_text="Empresa dona desta política.",
    )
    versao = models.PositiveIntegerField("Versão", default=1)
    ativo = models.BooleanField(
        "Ativa",
        default=False,
        help_text="Apenas uma versão ativa por tenant. Versões anteriores ficam inativas.",
    )
    documento_gerado = models.TextField(
        "Documento gerado",
        blank=True,
        help_text="Minuta da política gerada automaticamente a partir das seleções.",
    )
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)
    atualizado_por = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="politicas_ia_atualizadas",
        verbose_name="Atualizado por",
    )

    # ── Grupo K: Rastreabilidade do Criador
    nome_pf = models.CharField(
        "Nome da pessoa física (criador)",
        max_length=200,
        blank=True,
        help_text="Nome da pessoa que criou esta política dentro da empresa",
    )
    cargo = models.CharField(
        "Cargo dentro da empresa",
        max_length=100,
        blank=True,
        help_text="Cargo/função da pessoa criadora da política",
    )
    email_empresa = models.EmailField(
        "Email institucional do criador",
        blank=True,
        help_text="Email corporativo da pessoa criadora da política",
    )

    # ── Grupo A: Provedores LLM (whitelist, não modelos) ──────────────────
    provedores_permitidos = models.CharField(
        "Provedores LLM autorizados",
        max_length=300,
        blank=True,
        default="",
        help_text=(
            "Slugs separados por vírgula (ex.: openai,ollama). Vazio = nenhum provedor externo (fail-closed)."
        ),
    )

    # ── Grupo B: Tools e Capacidades ──────────────────────────────────────
    categorias_tools_permitidas = models.CharField(
        "Categorias de tools permitidas",
        max_length=100,
        blank=True,
        default="",
        help_text=(
            "Categorias separadas por vírgula: leitura, escrita, exclusao, rede_externa, sistema."
        ),
    )
    tools_proibidas = models.TextField(
        "Tools proibidas (lista nominal)",
        blank=True,
        default="",
        help_text=(
            "Slugs de tools expressamente proibidas, separados por vírgula. "
            "Prevale sobre a permissão de categoria e sobre as tools nativas listadas abaixo."
        ),
    )
    tools_nativas_permitidas = models.TextField(
        "Tools nativas permitidas (lista nominal)",
        blank=True,
        default="",
        help_text=(
            "Ferramentas nativas do ToolBus (Python) explicitamente autorizadas para os agentes deste tenant. "
            "Vazio = nenhuma tool nativa é liberada por padrão (fail-closed). "
            "A lista de proibidas prevale sobre esta lista."
        ),
    )

    # ── Grupo C: Isolamento e Execução ────────────────────────────────────
    micro_vm_obrigatorio = models.BooleanField(
        "Micro VM obrigatória",
        default=False,
        help_text="Acionar sandbox/micro VM antes de executar tools sensíveis.",
    )
    execucao_isolada = models.BooleanField(
        "Execução isolada",
        default=False,
        help_text="Executar agente em ambiente isolado do restante do sistema.",
    )
    rede_externa_permitida = models.BooleanField(
        "Rede externa permitida",
        default=False,
        help_text="Permitir que tools do agente chamem APIs externas (ex.: web, A2A remota).",
    )

    # ── Grupo D: Autonomia e Aprovação ────────────────────────────────────
    autonomia_nivel = models.CharField(
        "Nível de autonomia",
        max_length=20,
        choices=AUTONOMIA_CHOICES,
        default="aprovacao_humana",
    )
    requer_aprovacao_mutacao = models.BooleanField(
        "Requer aprovação para mutações",
        default=True,
        help_text="Tools de escrita/exclusão precisam de aprovação humana antes de executar.",
    )

    # ── Grupo E: Dados e Privacidade (LGPD) ───────────────────────────────
    dados_sensiveis_externo_permitido = models.BooleanField(
        "Dados sensíveis para provedor externo",
        default=False,
        help_text="Permitir envio de dados pessoais/sensíveis para LLMs externos.",
    )
    anonimizacao_obrigatoria = models.BooleanField(
        "Anonimização obrigatória",
        default=True,
        help_text="Anonimizar dados antes de enviar para processamento externo.",
    )
    retencao_dias = models.PositiveIntegerField(
        "Retenção (dias)",
        default=30,
        help_text="Dias para retenção de logs e sessões do tenant.",
    )

    # ── Grupo F: Conformidade (ISO 42001 / PL 2338) ───────────────────────
    nivel_risco_pl2338 = models.CharField(
        "Nível de risco (PL 2338/2023)",
        max_length=10,
        choices=NIVEL_RISCO_CHOICES,
        default="medio",
    )
    iso_42001_alinhado = models.BooleanField(
        "Alinhado ISO 42001",
        default=True,
        help_text="Sistema de gestão de IA alinhado à ISO/IEC 42001.",
    )
    auditoria_obrigatoria = models.BooleanField(
        "Auditoria obrigatória",
        default=True,
        help_text="Todas as decisões de bloqueio/liberação são registradas.",
    )
    revisao_periodica_dias = models.PositiveIntegerField(
        "Revisão periódica (dias)",
        default=90,
        help_text="Intervalo em dias para obrigar revisão da política.",
    )

    # ── Grupo G: A2A (Agent-to-Agent) ─────────────────────────────────────
    a2a_habilitado = models.BooleanField(
        "A2A habilitado",
        default=False,
        help_text="Permitir comunicação agent-to-agent via protocolo A2A.",
    )
    a2a_autenticacao_obrigatoria = models.BooleanField(
        "Autenticação A2A obrigatória",
        default=True,
        help_text="Bloquear Agent Cards com auth_type='none'.",
    )
    a2a_endpoints_permitidos = models.TextField(
        "Endpoints A2A permitidos",
        blank=True,
        default="",
        help_text="Domínios/URLs permitidos para agentes A2A remotos, separados por vírgula.",
    )
    a2a_circuit_breaker_obrigatorio = models.BooleanField(
        "Circuit breaker A2A obrigatório",
        default=True,
        help_text="Ativar circuit breaker automático em falhas consecutivas.",
    )
    a2a_delegacao_dados_sensiveis_permitida = models.BooleanField(
        "Delegação de dados sensíveis via A2A",
        default=False,
        help_text="Permitir delegação de mensagens com dados sensíveis para agentes externos.",
    )

    # ── Grupo H: Plugins ──────────────────────────────────────────────────
    plugin_habilitado = models.BooleanField(
        "Plugins habilitados",
        default=False,
        help_text="Permitir instalação e ativação de plugins no tenant.",
    )
    plugin_classificacao_maxima = models.CharField(
        "Classificação máxima de segurança de plugins",
        max_length=10,
        choices=CLASSIFICACAO_SEGURANCA_CHOICES,
        default="baixo",
        help_text="Plugins acima desta classificação não podem ser ativados.",
    )
    plugin_checksum_obrigatorio = models.BooleanField(
        "Checksum SHA-256 obrigatório",
        default=True,
        help_text="Exigir checksum de integridade no pacote .zip do plugin.",
    )
    plugin_permissoes_permitidas = models.TextField(
        "Permissões de plugin permitidas",
        blank=True,
        default="",
        help_text=(
            "Permissões separadas por vírgula: sandbox:execute, network:egress, fs:write. "
            "Vazio = nenhuma permissão de plugin."
        ),
    )

    # ── Grupo I: Skills ───────────────────────────────────────────────────
    skill_habilitada = models.BooleanField(
        "Skills customizadas habilitadas",
        default=False,
        help_text="Permitir criação e uso de skills customizadas pelo tenant.",
    )
    skill_scan_estatico_obrigatorio = models.BooleanField(
        "Scan estático de SKILL.md",
        default=True,
        help_text="Escanear SKILL.md por padrões perigosos antes de salvar.",
    )
    skill_dependencias_aprovadas = models.TextField(
        "Dependências de skill aprovadas",
        blank=True,
        default="",
        help_text="Pacotes Python permitidos em skills, separados por vírgula.",
    )
    skill_apenas_sistema_sensivel = models.BooleanField(
        "Apenas skills do sistema acessam recursos sensíveis",
        default=True,
        help_text="Só skills marcadas como is_system podem acessar sandbox/fs/rede.",
    )

    # ── Grupo J: MCPs (conectores externos) ───────────────────────────────
    mcp_habilitado = models.BooleanField(
        "Conexões MCP habilitadas",
        default=False,
        help_text="Permitir que agentes se conectem a servidores MCP externos.",
    )
    mcp_conectores_customizados_permitidos = models.BooleanField(
        "Conectores MCP customizados permitidos",
        default=False,
        help_text=(
            "Permitir conectores MCP sem preset de origem (SSE/Streamable HTTP configurados "
            "manualmente). Exige também a categoria 'outros' nas categorias permitidas. "
            "Desligado por padrão (fail-closed)."
        ),
    )
    mcp_categorias_permitidas = models.TextField(
        "Categorias de MCP permitidas",
        blank=True,
        default="",
        help_text=(
            "Categorias separadas por vírgula: email, docs, messaging, gestao, "
            "code, financeiro, crm, busca, dados, infra, monitor, fiscal, juridico, agro, outros. "
            "Vazio = nenhuma categoria é liberada (fail-closed)."
        ),
    )
    mcp_presets_permitidos = models.TextField(
        "Presets MCP permitidos",
        blank=True,
        default="",
        help_text=(
            "IDs dos presets MCP globais que este tenant pode ativar, separados por vírgula. "
            "Vazio = nenhum MCP é liberado (fail-closed)."
        ),
    )
    mcp_presets_proibidos = models.TextField(
        "Presets MCP proibidos",
        blank=True,
        default="",
        help_text=(
            "IDs dos presets MCP expressamente proibidos. "
            "Prevale sobre a permissão de presets permitidos."
        ),
    )

    # ── Sincronização do painel (rascunho → publicação) ─────────────────────
    skills_permitidas = models.TextField(
        "Skills permitidas (sincronizadas do painel)",
        blank=True,
        default="",
        help_text=(
            "IDs das skills atribuídas a usuários ou agentes no painel, separados por vírgula. "
            "Preenchido automaticamente ao atribuir no painel; exige publicação para valer."
        ),
    )
    plugins_permitidos = models.TextField(
        "Plugins permitidos (sincronizados do painel)",
        blank=True,
        default="",
        help_text=(
            "IDs das ativações de plugin atribuídas a agentes no painel, separados por vírgula. "
            "Preenchido automaticamente ao atribuir/ativar no painel; exige publicação para valer."
        ),
    )
    pendente_publicacao = models.BooleanField(
        "Alterações do painel pendentes de publicação",
        default=False,
        help_text=(
            "Marcado quando atribuições feitas no painel atualizam o rascunho. "
            "Limpo ao publicar a política."
        ),
    )

    # ── Grupo K: Validação da política ────────────────────────────────────
    validada_em = models.DateTimeField(
        "Validada em",
        null=True,
        blank=True,
        help_text="Data e hora em que um responsável validou a política.",
    )
    validada_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="politicas_validadas",
        verbose_name="Validada por",
        help_text="Responsável que validou a política deste tenant.",
    )

    class Meta:
        verbose_name = "Política de IA"
        verbose_name_plural = "Políticas de IA"
        ordering = ["-versao"]
        indexes = [
            models.Index(fields=["tenant", "ativo"]),
            models.Index(fields=["tenant", "versao"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"],
                condition=models.Q(ativo=True),
                name="unique_ativa_por_tenant",
            ),
        ]

    def __str__(self):
        status = "ativa" if self.ativo else "inativa"
        return f"Política IA v{self.versao} ({self.tenant.name}) — {status}"

    def save(self, *args, **kwargs):
        """Mantém apenas uma política ativa por tenant (soft-deactivate).

        A constraint `unique_ativa_por_tenant` é a garantia de banco; aqui a
        ativação desativa as anteriores antes do INSERT para que o fluxo
        "publicar nova versão" não estoure a constraint.
        """
        if self.ativo:
            (
                PoliticaIA.objects.filter(tenant_id=self.tenant_id, ativo=True)
                .exclude(pk=self.pk)
                .update(ativo=False)
            )
        super().save(*args, **kwargs)

    @property
    def provedores_lista(self) -> list[str]:
        """Slugs de provedores normalizados, sem vazios."""
        return [p.strip().lower() for p in self.provedores_permitidos.split(",") if p.strip()]

    @property
    def categorias_tools_lista(self) -> list[str]:
        return [c.strip().lower() for c in self.categorias_tools_permitidas.split(",") if c.strip()]

    @property
    def tools_proibidas_lista(self) -> list[str]:
        return [t.strip().lower() for t in self.tools_proibidas.split(",") if t.strip()]

    @property
    def tools_nativas_lista(self) -> list[str]:
        """Slugs de tools nativas autorizadas, normalizados, sem vazios."""
        return [t.strip().lower() for t in self.tools_nativas_permitidas.split(",") if t.strip()]

    @property
    def a2a_endpoints_lista(self) -> list[str]:
        return [e.strip().lower() for e in self.a2a_endpoints_permitidos.split(",") if e.strip()]

    @property
    def plugin_permissoes_lista(self) -> list[str]:
        return [
            p.strip().lower() for p in self.plugin_permissoes_permitidas.split(",") if p.strip()
        ]

    @property
    def skill_dependencias_lista(self) -> list[str]:
        return [
            d.strip().lower() for d in self.skill_dependencias_aprovadas.split(",") if d.strip()
        ]

    @property
    def mcp_categorias_lista(self) -> list[str]:
        return [c.strip().lower() for c in self.mcp_categorias_permitidas.split(",") if c.strip()]

    @property
    def mcp_presets_permitidos_lista(self) -> list[str]:
        return [p.strip() for p in self.mcp_presets_permitidos.split(",") if p.strip()]

    @property
    def mcp_presets_proibidos_lista(self) -> list[str]:
        return [p.strip() for p in self.mcp_presets_proibidos.split(",") if p.strip()]

    @property
    def skills_permitidas_lista(self) -> list[str]:
        """IDs de skills permitidas sincronizadas do painel."""
        return [s.strip() for s in self.skills_permitidas.split(",") if s.strip()]

    @property
    def plugins_permitidos_lista(self) -> list[str]:
        """IDs de plugins (ativações) permitidos sincronizados do painel."""
        return [p.strip() for p in self.plugins_permitidos.split(",") if p.strip()]

    def to_dict(self) -> dict:
        """Devolve a política como dicionário para injeção no state_data do grafo."""
        return {
            "versao": self.versao,
            "provedores_permitidos": self.provedores_lista,
            "categorias_tools_permitidas": self.categorias_tools_lista,
            "tools_proibidas": self.tools_proibidas_lista,
            "tools_nativas_permitidas": self.tools_nativas_lista,
            "micro_vm_obrigatorio": self.micro_vm_obrigatorio,
            "execucao_isolada": self.execucao_isolada,
            "rede_externa_permitida": self.rede_externa_permitida,
            "autonomia_nivel": self.autonomia_nivel,
            "requer_aprovacao_mutacao": self.requer_aprovacao_mutacao,
            "dados_sensiveis_externo_permitido": self.dados_sensiveis_externo_permitido,
            "anonimizacao_obrigatoria": self.anonimizacao_obrigatoria,
            "retencao_dias": self.retencao_dias,
            "nivel_risco_pl2338": self.nivel_risco_pl2338,
            "iso_42001_alinhado": self.iso_42001_alinhado,
            "auditoria_obrigatoria": self.auditoria_obrigatoria,
            "revisao_periodica_dias": self.revisao_periodica_dias,
            "a2a_habilitado": self.a2a_habilitado,
            "a2a_autenticacao_obrigatoria": self.a2a_autenticacao_obrigatoria,
            "a2a_endpoints_permitidos": self.a2a_endpoints_lista,
            "a2a_circuit_breaker_obrigatorio": self.a2a_circuit_breaker_obrigatorio,
            "a2a_delegacao_dados_sensiveis_permitida": self.a2a_delegacao_dados_sensiveis_permitida,
            "plugin_habilitado": self.plugin_habilitado,
            "plugin_classificacao_maxima": self.plugin_classificacao_maxima,
            "plugin_checksum_obrigatorio": self.plugin_checksum_obrigatorio,
            "plugin_permissoes_permitidas": self.plugin_permissoes_lista,
            "skill_habilitada": self.skill_habilitada,
            "skill_scan_estatico_obrigatorio": self.skill_scan_estatico_obrigatorio,
            "skill_dependencias_aprovadas": self.skill_dependencias_lista,
            "skill_apenas_sistema_sensivel": self.skill_apenas_sistema_sensivel,
            "mcp_habilitado": self.mcp_habilitado,
            "mcp_conectores_customizados_permitidos": (self.mcp_conectores_customizados_permitidos),
            "mcp_categorias_permitidas": self.mcp_categorias_lista,
            "mcp_presets_permitidos": self.mcp_presets_permitidos_lista,
            "mcp_presets_proibidos": self.mcp_presets_proibidos_lista,
            "skills_permitidas": self.skills_permitidas_lista,
            "plugins_permitidos": self.plugins_permitidos_lista,
            "pendente_publicacao": self.pendente_publicacao,
        }


# ── Grupo E: Configuração de Email por Tenant ───────────────────────────────


class EmailConfig(models.Model):
    """Configuração de servidor de email (IMAP/SMTP) por tenant.

    Suporta os 5 principais provedores (Gmail, Outlook, Yahoo, iCloud, Zoho)
    com servidores pré-configurados. A senha é armazenada criptografada.
    """

    PROVEDOR_GMAIL = "gmail"
    PROVEDOR_OUTLOOK = "outlook"
    PROVEDOR_YAHOO = "yahoo"
    PROVEDOR_ICLOUD = "icloud"
    PROVEDOR_ZOHO = "zoho"

    PROVEDORES_EMAIL_CHOICES = (
        (PROVEDOR_GMAIL, "Gmail"),
        (PROVEDOR_OUTLOOK, "Outlook / Office 365"),
        (PROVEDOR_YAHOO, "Yahoo Mail"),
        (PROVEDOR_ICLOUD, "iCloud Mail"),
        (PROVEDOR_ZOHO, "Zoho Mail"),
    )

    # Servidores pré-configurados por provedor (IMAP / SMTP)
    _SERVIDORES_PRE_CONFIGURADOS = {
        PROVEDOR_GMAIL: {
            "imap_host": "imap.gmail.com",
            "imap_port": 993,
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 587,
        },
        PROVEDOR_OUTLOOK: {
            "imap_host": "outlook.office365.com",
            "imap_port": 993,
            "smtp_host": "smtp.office365.com",
            "smtp_port": 587,
        },
        PROVEDOR_YAHOO: {
            "imap_host": "imap.mail.yahoo.com",
            "imap_port": 993,
            "smtp_host": "smtp.mail.yahoo.com",
            "smtp_port": 465,
        },
        PROVEDOR_ICLOUD: {
            "imap_host": "imap.mail.me.com",
            "imap_port": 993,
            "smtp_host": "smtp.mail.me.com",
            "smtp_port": 587,
        },
        PROVEDOR_ZOHO: {
            "imap_host": "imap.zoho.com",
            "imap_port": 993,
            "smtp_host": "smtp.zoho.com",
            "smtp_port": 465,
        },
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="email_configs",
        verbose_name="Usuário",
        help_text="Usuário humano dono desta configuração de email.",
    )
    agent_template = models.ForeignKey(
        "agente_runtime.AgentTemplate",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="email_configs",
        verbose_name="Agente (opcional)",
        help_text="Vincula esta configuração a um agente específico (opcional). "
        "Quando preenchido, apenas este agente pode usar a configuração.",
    )
    provedor = models.CharField(
        "Provedor de email",
        max_length=20,
        choices=PROVEDORES_EMAIL_CHOICES,
    )
    imap_host = models.CharField("Servidor IMAP", max_length=255)
    imap_port = models.PositiveIntegerField("Porta IMAP", default=993)
    imap_usuario = models.CharField("Usuário IMAP", max_length=255)
    imap_senha = models.CharField(
        "Senha IMAP (criptografada)",
        max_length=500,
        help_text="Senha armazenada criptografada via vault.",
    )
    smtp_host = models.CharField("Servidor SMTP", max_length=255)
    smtp_port = models.PositiveIntegerField("Porta SMTP", default=587)
    ativo = models.BooleanField("Ativo", default=False)
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Configuração de Email"
        verbose_name_plural = "Configurações de Email"
        unique_together = [("user", "provedor"), ("agent_template", "provedor")]

    def __str__(self):
        origem = self.agent_template.name if self.agent_template else self.user.username
        return f"{origem} / {self.get_provedor_display()}"

    @property
    def tenant(self):
        """Deriva o tenant do usuário ou do agente vinculado."""
        if self.agent_template_id:
            dept = self.agent_template.department
            return dept.tenant if dept else None
        try:
            employee = self.user.employee
            return employee.get_tenant()
        except Exception:
            return None

    def save(self, *args, **kwargs):
        # Aplica servidores pré-configurados se não forem informados explicitamente
        pre = self._SERVIDORES_PRE_CONFIGURADOS.get(self.provedor, {})
        if not self.imap_host:
            self.imap_host = pre.get("imap_host", "")
        if not self.imap_port:
            self.imap_port = pre.get("imap_port", 993)
        if not self.smtp_host:
            self.smtp_host = pre.get("smtp_host", "")
        if not self.smtp_port:
            self.smtp_port = pre.get("smtp_port", 587)
        super().save(*args, **kwargs)

    def definir_senha_imap(self, senha_texto_plano: str) -> None:
        """Armazena a senha criptografada."""
        from cryptography.fernet import Fernet
        from django.conf import settings

        chave = self._chave_fernet(settings)
        fernet = Fernet(chave)
        self.imap_senha = fernet.encrypt(senha_texto_plano.encode()).decode()

    def obter_senha_imap(self) -> str:
        """Decriptografa e retorna a senha IMAP."""
        from cryptography.fernet import Fernet
        from django.conf import settings

        chave = self._chave_fernet(settings)
        fernet = Fernet(chave)
        return fernet.decrypt(self.imap_senha.encode()).decode()

    @staticmethod
    def _chave_fernet(settings) -> bytes:
        """Deriva uma chave Fernet determinística a partir do SECRET_KEY."""
        import base64

        secreto = getattr(settings, "SECRET_KEY", "chave-padrao-desenvolvimento")
        # Fernet requer 32 bytes base64-urlsafe. Usa os primeiros 32 bytes do SHA256.
        import hashlib

        digest = hashlib.sha256(secreto.encode()).digest()
        return base64.urlsafe_b64encode(digest)


class AtivacaoTrilhaEtapa(models.Model):
    """Estado persistido da trilha de ativação da Empresa (etapas 2–5).

    A etapa 1 (Política de IA) é derivada de ``PoliticaIA.ativo``.
    A etapa 6 (Operar) é derivada do conjunto de sinais/prontidão.
    """

    ETAPA_CHOICES = (
        (2, "Conexão de IA (modelo/chave)"),
        (3, "Estrutura (organograma)"),
        (4, "Capacidades (MCP/Skills/RAG)"),
        (5, "Primeiro colaborador"),
    )

    STATUS_PENDENTE = "pendente"
    STATUS_EM_ANDAMENTO = "em_andamento"
    STATUS_CONCLUIDA = "concluida"
    STATUS_PULADA = "pulada"
    STATUS_CHOICES = (
        (STATUS_PENDENTE, "Pendente"),
        (STATUS_EM_ANDAMENTO, "Em andamento"),
        (STATUS_CONCLUIDA, "Concluída"),
        (STATUS_PULADA, "Pulada"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        "multi_tenant.Tenant",
        on_delete=models.CASCADE,
        related_name="ativacao_trilha_etapas",
        verbose_name="Empresa",
    )
    etapa = models.PositiveSmallIntegerField("Etapa", choices=ETAPA_CHOICES)
    status = models.CharField(
        "Status", max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDENTE
    )
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        verbose_name = "Etapa da trilha de ativação"
        verbose_name_plural = "Etapas da trilha de ativação"
        unique_together = [("tenant", "etapa")]
        ordering = ["etapa"]

    def __str__(self) -> str:
        return f"{self.tenant_id} · etapa {self.etapa} · {self.status}"
