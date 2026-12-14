# TRACE: 008-alta-coesao-baixo-acoplamento | Testes das telas de gestão: onboarding, governança, billing/motor LLM, | sha256:e527764c
"""Testes das telas de gestão: onboarding, governança, billing/motor LLM,
MCP, base de conhecimento e painel.
"""

from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from agente_runtime.models import AgentTemplate
from billing_byok.models import BillingPlan, TenantByokConfig, TenantModelConfig
from mcp_hub.models import McpServerConnector
from multi_tenant.models import Department, Employee, GovernanceLevel, Tenant
from rag.models import RagDocumento


def criar_empresa():
    tenant = Tenant.objects.create(name="Empresa Teste", active_plan_status="ACTIVE")
    plano = BillingPlan.objects.create(name="Plano Pro", price_monthly=199.00)
    TenantByokConfig.objects.create(tenant=tenant, plan=plano, max_monthly_budget=500)
    dept = Department.objects.create(tenant=tenant, name="Financeiro")
    return tenant, dept


def criar_usuario(papel, dept, username="usuario"):
    user = User.objects.create_user(username=username, password="admin123")
    Employee.objects.create(
        user=user,
        department=dept,
        is_tenant_admin=(papel == "admin"),
        is_department_admin=(papel in ("admin", "supervisor")),
    )
    return user


@pytest.mark.django_db
def test_onboarding_cria_empresa_e_super_admin():
    BillingPlan.objects.create(name="Plano Pro", price_monthly=199.00)
    client = Client()
    resp = client.post(
        reverse("interface_no_code:registro"),
        {
            "nome_empresa": "Nova Empresa",
            "nome_departamento": "Geral",
            "plano": BillingPlan.objects.first().id,
            "username": "admin",
            "nome_completo": "Admin Mestre",
            "email": "admin@empresa.com",
            "senha": "segredo123",
            "confirmar_senha": "segredo123",
        },
    )
    assert resp.status_code == 302
    assert resp.url == reverse("interface_no_code:home")

    tenant = Tenant.objects.get(name="Nova Empresa")
    emp = Employee.objects.get(user__username="admin")
    assert emp.is_tenant_admin is True
    assert emp.department.tenant == tenant
    assert TenantByokConfig.objects.filter(tenant=tenant).exists()

    client.logout()
    assert client.login(username="admin", password="segredo123")


@pytest.mark.django_db
def test_onboarding_senhas_diferentes_nao_cria_tenant():
    BillingPlan.objects.create(name="Plano Pro", price_monthly=199.00)
    client = Client()
    resp = client.post(
        reverse("interface_no_code:registro"),
        {
            "nome_empresa": "Outra",
            "nome_departamento": "Geral",
            "plano": BillingPlan.objects.first().id,
            "username": "admin2",
            "nome_completo": "Admin",
            "email": "a@b.com",
            "senha": "uma",
            "confirmar_senha": "outra",
        },
    )
    assert resp.status_code == 200
    assert not Tenant.objects.filter(name="Outra").exists()


@pytest.mark.django_db
def test_governanca_negada_para_funcionario():
    _, dept = criar_empresa()
    criar_usuario("funcionario", dept)
    client = Client()
    assert client.login(username="usuario", password="admin123")
    resp = client.get(reverse("interface_no_code:governanca"))
    assert resp.status_code == 403
    resp = client.get(reverse("interface_no_code:usuarios"))
    assert resp.status_code == 403


@pytest.mark.django_db
def test_governanca_permite_tenant_admin():
    _, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")
    resp = client.get(reverse("interface_no_code:governanca"))
    assert resp.status_code == 200
    resp = client.get(reverse("interface_no_code:usuarios"))
    assert resp.status_code == 200


@pytest.mark.django_db
def test_departamento_criar_e_duplicado_rejeitado():
    tenant, _ = criar_empresa()
    criar_usuario("admin", Department.objects.get(tenant=tenant), username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(
        reverse("interface_no_code:departamento_novo"),
        {"name": "Comercial", "description": "Vendas"},
    )
    assert resp.status_code == 302
    assert Department.objects.filter(tenant=tenant, name="Comercial").exists()

    resp = client.post(
        reverse("interface_no_code:departamento_novo"),
        {"name": "Comercial", "description": ""},
    )
    assert resp.status_code == 200
    assert Department.objects.filter(tenant=tenant, name="Comercial").count() == 1


@pytest.mark.django_db
def test_usuario_supervisor_criado_pelo_admin():
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(
        reverse("interface_no_code:usuario_novo"),
        {
            "username": "super",
            "nome_completo": "Supervisor Depto",
            "email": "super@empresa.com",
            "senha": "admin123",
            "papel": "supervisor",
            "departamento": dept.id,
        },
    )
    assert resp.status_code == 302
    emp = Employee.objects.get(user__username="super")
    assert emp.is_department_admin is True
    assert emp.is_tenant_admin is False

    resp = client.get(reverse("interface_no_code:usuarios"))
    assert "Supervisor Depto" in resp.content.decode()


@pytest.mark.django_db
def test_nivel_governanca_criado():
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(
        reverse("interface_no_code:nivel_novo"),
        {
            "name": "Analista",
            "pode_criar_agentes": "on",
            "pode_ver_auditoria": "on",
        },
    )
    assert resp.status_code == 302
    nivel = GovernanceLevel.objects.get(tenant=tenant, name="Analista")
    assert nivel.pode_criar_agentes is True
    assert nivel.pode_ver_auditoria is True
    assert nivel.pode_gerenciar_billing is False


@pytest.mark.django_db
def test_llm_config_ativo_e_unicidade():
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(
        reverse("interface_no_code:llm_config_novo"),
        {
            "provider": "deepseek",
            "model_name": "deepseek-chat",
            "is_active": True,
            "api_key": "sk-teste-deepseek",
        },
    )
    assert resp.status_code == 302
    primeiro = TenantModelConfig.objects.get(tenant=tenant, provider="deepseek")

    resp = client.post(
        reverse("interface_no_code:llm_config_novo"),
        {
            "provider": "openai",
            "model_name": "gpt-4o",
            "is_active": True,
            "api_key": "sk-teste-openai",
        },
    )
    assert resp.status_code == 302
    primeiro.refresh_from_db()
    assert primeiro.is_active is False
    assert TenantModelConfig.objects.filter(tenant=tenant, is_active=True).count() == 1


@pytest.mark.django_db
def test_llm_config_exige_api_key():
    """Sem chave o modelo não é criado (fail-closed)."""
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(
        reverse("interface_no_code:llm_config_novo"),
        {"provider": "deepseek", "model_name": "deepseek-chat", "is_active": True},
    )
    assert resp.status_code == 200
    assert not TenantModelConfig.objects.filter(tenant=tenant).exists()


@pytest.mark.django_db
def test_byok_atualizado():
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")

    plano2 = BillingPlan.objects.create(name="Enterprise", price_monthly=999.00)
    resp = client.post(
        reverse("interface_no_code:byok"),
        {
            "plan": plano2.id,
            "byok_enabled": True,
            "byok_provider": "anthropic",
            "byok_model_name": "claude-3-5-sonnet",
            "byok_api_base_url": "https://api.anthropic.com",
            "max_monthly_budget": 1234.50,
        },
    )
    assert resp.status_code == 302
    config = TenantByokConfig.objects.get(tenant=tenant)
    assert config.plan == plano2
    assert config.byok_enabled is True
    assert config.byok_provider == "anthropic"
    # Plano único open-source (ilimitado): orçamento mensal não é configurável.
    assert config.max_monthly_budget is None


class VaultFake:
    """Substituto do adaptador de Vault para os testes (sem disco)."""

    def __init__(self):
        self.segredos = {}

    def set_secret(self, tenant_id, provider, api_key):
        ref = f"{tenant_id}:{provider}:fake"
        self.segredos[ref] = api_key
        return ref

    def get_secret(self, vault_ref):
        return self.segredos.get(vault_ref)

    def revoke_secret(self, vault_ref):
        if vault_ref in self.segredos:
            del self.segredos[vault_ref]


@pytest.mark.django_db
def test_byok_salva_chave_no_vault(monkeypatch):
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    vault = VaultFake()
    monkeypatch.setattr("billing_byok.services.vault.obter_adaptador_vault", lambda: vault)

    client = Client()
    assert client.login(username="dono", password="admin123")
    config = TenantByokConfig.objects.get(tenant=tenant)

    resp = client.post(
        reverse("interface_no_code:byok"),
        {
            "acao": "salvar",
            "plan": config.plan_id,
            "byok_enabled": True,
            "byok_provider": "openai",
            "byok_model_name": "gpt-4o-mini",
            "byok_api_base_url": "https://api.openai.com",
            "byok_api_key": "sk-teste-123",
            "max_monthly_budget": 300,
        },
    )
    assert resp.status_code == 302
    config.refresh_from_db()
    assert config.byok_api_key_vault_ref.endswith(":fake")
    assert vault.get_secret(config.byok_api_key_vault_ref) == "sk-teste-123"


@pytest.mark.django_db
def test_byok_testar_conexao_sucesso_e_falha(monkeypatch):
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    config = TenantByokConfig.objects.get(tenant=tenant)
    config.byok_enabled = True
    config.byok_provider = "openai"
    config.byok_model_name = "gpt-4o-mini"
    config.byok_api_key_vault_ref = f"{tenant.id}:openai:fake"
    config.save()

    class RoteadorFake:
        def __init__(self, resposta=None, erro=None):
            self.resposta = resposta
            self.erro = erro

        def chamar(self, tenant_id, messages, max_tokens=4096, hyperparameters=None):
            if self.erro:
                raise self.erro
            return self.resposta

    monkeypatch.setattr(
        "billing_byok.services.roteador.RoteadorLLM",
        lambda: RoteadorFake(resposta={"content": "OK", "usage": {"total_tokens": 42}}),
    )
    client = Client()
    assert client.login(username="dono", password="admin123")

    resp = client.post(reverse("interface_no_code:byok"), {"acao": "testar"})
    assert resp.status_code == 302
    pagina = client.get(resp.url).content.decode()
    assert "Conexão OK" in pagina

    from billing_byok.services.roteador import ChaveInvalida

    monkeypatch.setattr(
        "billing_byok.services.roteador.RoteadorLLM",
        lambda: RoteadorFake(erro=ChaveInvalida("Chave inválida para openai.")),
    )
    resp = client.post(reverse("interface_no_code:byok"), {"acao": "testar"})
    assert resp.status_code == 302
    pagina = client.get(resp.url).content.decode()
    assert "Falha na conexão" in pagina


@pytest.mark.django_db
def test_byok_testar_sem_chave_avisa(monkeypatch):
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    client = Client()
    assert client.login(username="dono", password="admin123")
    resp = client.post(reverse("interface_no_code:byok"), {"acao": "testar"})
    assert resp.status_code == 302
    assert TenantByokConfig.objects.get(tenant=tenant).byok_api_key_vault_ref == ""


@pytest.mark.django_db
def test_byok_remover_chave(monkeypatch):
    tenant, dept = criar_empresa()
    criar_usuario("admin", dept, username="dono")
    config = TenantByokConfig.objects.get(tenant=tenant)
    config.byok_api_key_vault_ref = f"{tenant.id}:openai:fake"
    config.save()

    vault = VaultFake()
    vault.segredos[config.byok_api_key_vault_ref] = "sk-teste-123"
    monkeypatch.setattr("billing_byok.services.vault.obter_adaptador_vault", lambda: vault)

    client = Client()
    assert client.login(username="dono", password="admin123")
    resp = client.post(reverse("interface_no_code:byok"), {"acao": "remover"})
    assert resp.status_code == 302
    config.refresh_from_db()
    assert config.byok_api_key_vault_ref == ""
    assert config.byok_api_key_vault_ref not in vault.segredos


@pytest.mark.django_db
def test_chat_avisa_quando_ia_nao_conectada():
    tenant, dept = criar_empresa()
    criar_usuario("funcionario", dept, username="joao")
    client = Client()
    assert client.login(username="joao", password="admin123")
    resp = client.get(reverse("interface_no_code:chat_agente"))
    assert resp.status_code == 200
    assert "ainda não está conectada" in resp.content.decode()

    config = TenantByokConfig.objects.get(tenant=tenant)
    config.byok_enabled = True
    config.byok_api_key_vault_ref = f"{tenant.id}:openai:fake"
    config.save()
    resp = client.get(reverse("interface_no_code:chat_agente"))
    assert "ainda não está conectada" not in resp.content.decode()


@pytest.mark.django_db
def test_mcp_negado_funcionario_e_criado_por_supervisor(monkeypatch):
    _, dept = criar_empresa()
    criar_usuario("funcionario", dept, username="joao")
    client = Client()
    assert client.login(username="joao", password="admin123")
    resp = client.get(reverse("mcp_hub:mcp_lista"))
    assert resp.status_code == 403

    # O conector SSE valida DNS antes de gravar; não depender da rede no teste.
    monkeypatch.setattr("mcp_hub.models.socket.gethostbyname", lambda host: "203.0.113.10")

    criar_usuario("supervisor", dept, username="sup")
    client.login(username="sup", password="admin123")
    resp = client.post(
        reverse("mcp_hub:mcp_novo"),
        {
            "name": "GitHub",
            "transport_type": "SSE",
            "command": "",
            "args": "[]",
            "endpoint_url": "https://mcp.github.com/sse",
            "is_active": True,
        },
    )
    assert resp.status_code == 302
    assert McpServerConnector.objects.filter(department=dept, name="GitHub").exists()


@pytest.mark.django_db
def test_mcp_connector_recusa_host_sem_dns():
    """Hostname que não resolve não vira conector (fail-closed)."""
    _, dept = criar_empresa()
    criar_usuario("supervisor", dept, username="sup")
    client = Client()
    assert client.login(username="sup", password="admin123")

    resp = client.post(
        reverse("mcp_hub:mcp_novo"),
        {
            "name": "DNS Inválido",
            "transport_type": "SSE",
            "endpoint_url": "https://host-inexistente.invalid/sse",
            "is_active": True,
        },
    )
    assert resp.status_code == 200
    assert not McpServerConnector.objects.filter(name="DNS Inválido").exists()


@pytest.mark.django_db
def test_conhecimento_upload(monkeypatch):
    _, dept = criar_empresa()
    criar_usuario("supervisor", dept, username="sup")
    client = Client()
    assert client.login(username="sup", password="admin123")

    def fake_indexar(department, caminho, **kw):
        return RagDocumento.objects.create(
            department=department,
            document_name=Path(caminho).name,
            status="INDEXED",
            chunk_total=2,
        )

    monkeypatch.setattr("rag.pipeline.indexar_documento", fake_indexar)

    arquivo = SimpleUploadedFile("nota.md", b"# Nota\nConteudo do documento.", "text/markdown")
    resp = client.post(
        reverse("interface_no_code:conhecimento_enviar"),
        {"arquivo": arquivo, "descricao": "Nota de reuniao", "escopo": "departamento"},
    )
    assert resp.status_code == 302
    doc = RagDocumento.objects.get(department=dept)
    assert doc.status == "INDEXED"
    assert doc.chunk_total == 2


@pytest.mark.django_db
def test_painel_custos_supervisor_e_seguranca_admin():
    _, dept = criar_empresa()
    criar_usuario("supervisor", dept, username="sup")
    client = Client()
    assert client.login(username="sup", password="admin123")
    resp = client.get(reverse("interface_no_code:painel_custos"))
    assert resp.status_code == 200

    resp = client.get(reverse("interface_no_code:painel_seguranca"))
    assert resp.status_code == 403

    criar_usuario("admin", dept, username="dono")
    client.login(username="dono", password="admin123")
    resp = client.get(reverse("interface_no_code:painel_seguranca"))
    assert resp.status_code == 200


@pytest.mark.django_db
def test_designer_editar_e_ativar_agente():
    tenant, dept = criar_empresa()
    criar_usuario("supervisor", dept, username="sup")
    client = Client()
    assert client.login(username="sup", password="admin123")

    template = AgentTemplate.objects.create(
        department=dept, name="Assistente", life_status="PRONTO"
    )

    resp = client.post(
        reverse("interface_no_code:editar_agente", args=[template.id]),
        {
            "nome": "Assistente v2",
            "persona_prompt": "Voce e um analista.",
            "tool_allowlist": ["file_skill_office", "web_skill"],
            "blueprint": "react_loop",
        },
    )
    assert resp.status_code == 302
    template.refresh_from_db()
    assert template.name == "Assistente v2"
    assert template.tool_allowlist == ["file_skill_office", "web_skill"]

    resp = client.post(reverse("interface_no_code:status_agente", args=[template.id, "ativar"]))
    assert resp.status_code == 302
    template.refresh_from_db()
    assert template.life_status == "ATIVO"
    assert template.is_active is True
