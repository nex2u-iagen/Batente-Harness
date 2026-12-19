# mcp_hub

> Marketplace MCP com presets (incl. verticais BR e conectores OAuth nativos), instalacao, ativacao e auditoria. Controle de egress por allowlist de domínios.

**Conecta com:** ferramentas (McpServerConnector), agente_runtime (AgentTemplate)

**Segurança e governança:**
- Egress permitido apenas para domínios na allowlist (EGRESS_ALLOWED_DOMAINS)
- Health check automático de conectores MCP
- McpActivationLog para rastreabilidade de ativações
- api_key_vault_ref para segredos de API (nunca em texto claro)

---

## Primeiro usuário / super admin

O super admin é o primeiro usuário com acesso total ao ambiente e habilita o marketplace de presets MCP e a gestão de conectores.

```bash
# dev / local
uv run python manage.py migrate
uv run python manage.py createsuperuser

# modo full / produção (Docker)
docker compose up -d postgres
docker compose run --rm migrate
docker compose run --rm app python manage.py createsuperuser
docker compose up -d app celery celery-beat
```

> **Versão 1 — Divulgação (tudo completo):** em produção (`DEBUG=False`) use `DJANGO_SECRET_KEY` real, PostgreSQL, `ALLOWED_HOSTS` sem curingas e `VAULT_MODE=hashicorp`. O super admin acessa `/admin/` e `/super-admin/`.

## Visao Geral

```
┌─────────────────────────────────────────────────────┐
│                  MCP Hub                             │
│           (marketplace de presets MCP)               │
├─────────────────────────────────────────────────────┤
│                                                      │
│  ┌──────────────────────────────────────────────┐   │
│  │            Presets McpPreset                  │   │
│  │  ┌─────────┐ ┌─────────┐ ┌─────────┐        │   │
│  │  │ Google  │ │Microsoft│ │ Slack   │ ...     │   │
│  │  │Workspace│ │  365    │ │         │         │   │
│  │  └─────────┘ └─────────┘ └─────────┘        │   │
│  │  ┌─────────┐ ┌─────────┐ ┌─────────┐        │   │
│  │  │ Fiscal  │ │Juridico │ │  Agro   │  BR    │   │
│  │  │  BR     │ │  BR     │ │  BR     │        │   │
│  │  └─────────┘ └─────────┘ └─────────┘        │   │
│  └──────────────────────────────────────────────┘   │
│                       │                              │
│                       ▼                              │
│  ┌──────────────────────────────────────────────┐   │
│  │         McpServerConnector                    │   │
│  │    (instancia ativa por departamento)         │   │
│  └──────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

---

## Modelos

### McpPreset

Template pre-configurado de servidor MCP.

| Campo | Tipo | Descricao |
|-------|------|-----------|
| `nome` | CharField | Nome do preset |
| `descricao` | TextField | Descricao |
| `categoria` | Choice | 15 categorias |
| `transport_type` | Choice | STDIO / SSE / STREAMABLE_HTTP |
| `command` | CharField | Comando |
| `args` | JSONField | Argumentos |
| `config_fields` | JSONField | Campos dinamicos para UI |
| `requires_api_key` | BooleanField | Requer chave de API |
| `api_key_env_var` | CharField | Variavel de ambiente |
| `oauth_nativo` | BooleanField | Conexao OAuth 2.1 nativa (DCR + PKCE), sem API key manual |

### McpServerConnector

Conexao MCP ativa (versao estendida com health checks).

| Campo | Tipo | Descricao |
|-------|------|-----------|
| `health_status` | Choice | unknown / healthy / error |
| `last_health_check` | DateTimeField | Ultimo check |
| `api_key_vault_ref` | CharField | Referencia Vault |
| `preset_origin` | FK -> McpPreset | Preset de origem |
| `user_config` | JSONField | Configuracao do usuario |

### McpActivationLog

Log de ativacao de presets (rastreabilidade).

| Campo | Tipo | Descricao |
|-------|------|-----------|
| `employee` | FK -> Employee | Funcionario |
| `preset` | FK -> McpPreset | Preset ativado |
| `metodo` | Choice | wizard / copilot / oauth |
| `message_text` | TextField | Mensagem de ativacao |

---

## 15 Categorias de Presets

| Categoria | Exemplos |
|-----------|----------|
| **Produtividade** | Google Workspace, Microsoft 365 |
| **Comunicacao** | Slack, Discord, WhatsApp Business |
| **CRM** | Salesforce, HubSpot |
| **Financeiro** | Stripe, PayPal |
| **Search** | Brave Search, Tavily |
| **Infra** | GitHub, GitLab, Docker |
| **Fiscal BR** | NFSe, NFe, e-Social |
| **Juridico BR** | Consulta processual, DIAT |
| **Agro BR** | SAFRA, Rallys, commodities |

---

## Fluxo de Instalacao

```
1. Usuario browse MCP Hub
        │
        ▼
2. Seleciona preset
        │
        ▼
3. Configura API key (se necessario)
        │
        ▼
4. Ativa para departamento
        │
        ▼
5. McpServerConnector criado
        │
        ▼
6. Health check automatico
        │
        ▼
7. Disponivel para AgentTemplate
```

Para presets com `oauth_nativo`, o passo 3 vira **Conectar**: o fluxo OAuth
(DCR + PKCE) abre a autorização no provedor e só cria o conector no callback
autorizado.

### Credenciais da API key (Vault)

A chave digitada no passo 3 é gravada **só** no Vault e a UI guarda a referência
(`McpCredentialService.salvar_credencial` → `mcp_<preset>_<campo>`); nada de chave em
texto puro no banco ou no HTML.

**Fail-closed:** com `VAULT_MODE` vazio (sem Vault configurado) não há onde gravar o
segredo — o serviço levanta `VaultIndisponivel` em vez de falhar com `AttributeError`
ou silenciosamente gravar em `.env`. Em produção use `VAULT_MODE=hashicorp`
(`billing_byok/services/vault.py`); `VAULT_MODE=""` é válido só em dev sem Vault.

---

### OAuth nativo (ex.: Nubank Oficial)

Presets marcados com `oauth_nativo=True` não usam API key manual. O Batente
descobre os metadados do provedor (RFC 9728/8414), registra um cliente público
via DCR (RFC 7591), aplica PKCE S256 e envia o usuário para a autorização no
app do provedor. O retorno é validado por `state` e `iss`; o token fica no
Vault e o conector é criado ativo.

- Nenhum PIN, senha ou código é pedido no chat ou na UI.
- O escopo padrão do Nubank é `agent:read`; pagamentos/administração não são
  solicitados automaticamente.
- O teste de conexão lista ferramentas, sem consultar dados financeiros nem
  iniciar Pix.
- Sem refresh token no Nubank: token expirado exige **Reconectar** no detalhe
  do conector.

Guia completo: [`docs/mcp-nubank-oficial.md`](../docs/mcp-nubank-oficial.md).

---

## Conexao com o Harness

| App | Dependencia |
|-----|------------|
| ferramentas | McpPreset -> McpServerConnector |
| agente_runtime | AgentTemplate.mcp_servers -> McpServerConnector |
| interface_no_code | MCP Hub UI, wizard |

---

## Testes

```powershell
uv run python -m pytest mcp_hub/tests/ -v
```
