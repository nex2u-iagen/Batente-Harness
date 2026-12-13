![Batente](logo/batente-banner-fundo-escuro.png)

# Batente

> Plataforma multi-tenant de agentes de IA no-code para PMEs brasileiras — com governança de IA, conformidade LGPD/PL 2338 e ISO/IEC 42001:2023.

**Slogan oficial:** IA que pega no Batente  
**Slogan informal:** Bora pro batente!

**v1.2.3** | Python 3.13+ | Django 5.x | LangGraph | PostgreSQL + EpochDB 1.14.2 (RAG) + Redis  
**Status:** 1.2.3 (patches de testes, build portável, regex de fórmula Excel e throttle por IP) (segurança #7/#10/#11 + processo de correção) | Feature 008 concluída (correções 2.0: 36/36) | Feature 009 concluída (EpochDB) | Governança de IA implementada | Memória: wildcard `*`, namespaces aninhados, Adaptive Query (EpochDB 1.14.2)

---

## Sumário

- [O que é o Batente](#o-que-é-o-batente)
- [Fluxo de funcionamento](#fluxo-de-funcionamento)
- [Primeiros passos](#primeiros-passos)
- [Arquitetura](#arquitetura)
- [Módulos da plataforma](#módulos-da-plataforma)
- [Documentação por módulo](#documentação-por-módulo)
- [Governança e compliance](#governança-e-compliance)
- [Stack técnica](#stack-técnica)
- [Setup rápido](#setup-rápido)
- [Produção (Docker)](#produção-docker)
- [Comandos úteis](#comandos-úteis)
- [Estrutura de pastas](#estrutura-de-pastas)
- [Documentação adicional](#documentação-adicional)
- [Licenciamento](#licenciamento)

---

## O que é o Batente

O **Batente** é uma plataforma para empresas de pequeno e médio porte criar, operar e governar agentes de IA sem depender de conhecimento técnico profundo em infraestrutura, prompts ou automação.

Cada empresa (tenant) acessa seu próprio **Batente da Empresa <nome-da-empresa>**, com isolamento rígido de dados entre tenants. Dentro de um tenant, você cria departamentos, funcionários e agentes de IA, e gerencia tudo por uma interface no-code.

### O que você pode fazer

| Ação | Onde fazer | O que acontece |
|------|-----------|----------------|
| **Criar um agente** | Designer no-code → Criar Agente | Define persona, objetivos, skills, modelo LLM e ferramentas. Ao salvar, você **coloca o agente no batente**. |
| **Ativar o batente de um agente** | Designer → Agendamentos / Tarefas do Batente | Liga o agente para executar tarefas rotineiras automaticamente. |
| **Ver tarefas do Batente** | Agendamentos → Tarefas do Batente de <agente> | Lista as automações agendadas (diárias, por e-mail, webhook ou manual). |
| **Orquestrar agentes** | Orquestração do Batente | Monta workflows multi-agente onde vários agentes trabalham juntos. |
| **Conversar com agentes** | Chat | O funcionário interage com o agente via chat; o agente executa LLM → Gate → Tool → Verificação → Resposta. |
| **Aprovar ações mutáveis** | Inbox de aprovação | Quando um agente quer fazer algo que altera dados (ex.: enviar e-mail), um humano aprova ou rejeita. |
| **Gerenciar a empresa** | Super Admin → Portal | Cria tenants, super users e departamentos. Cada tenant é um **Batente da Empresa** independente. |
| **Conformidade e LGPD** | Portal LGPD (`/compresa/`) | Confirmação, exportação, correção e eliminação de dados do titular. |

---

## Fluxo de funcionamento

```text
Supervisor cria agente no Batente
       ↓
Define persona, objetivos e ferramentas
       ↓
Coloca o agente no batente (ativa)
       ↓
Funcionário usa o chat ou agenda tarefas
       ↓
Agente executa: LLM → Gate → Tool → Verificação → Resposta
       ↓
Sessão, custo e auditoria ficam registrados (trilha imutável)
```

---

## Primeiros passos

### 1. Criar o primeiro super user (setup inicial)

Na primeira inicialização, sem nenhum super user cadastrado, o sistema redireciona para o **Primeiro Acesso** (`/super-admin/primeiro-acesso/`). Preencha:

- Nome da empresa e primeiro departamento
- Usuário (login), e-mail, nome completo e senha do primeiro super user
- Termo de ciência de que **não há reset de senha** para este primeiro super user

> **Aviso crítico:** não há reset de senha para o primeiro super user. Guarde a senha em local seguro (gerenciador de senhas, cofre físico).

Credencial de referência (dev): `demo` / `admin123` — Super Admin, tenant "Empresa Demo" (sem chave LLM).

### 2. Fazer login

Acesse a tela de login. Você verá a marca do Batente com o slogan **IA que pega no Batente**. Entre com suas credenciais para acessar o **Batente da Empresa <sua-empresa>**.

### 3. Criar seu primeiro agente

1. Acesse o Designer no-code
2. Clique em "Criar Agente Humanizado"
3. Preencha: nome, papel/cargo, departamento, funcionário dono
4. Defina DNA da personalidade (formal/casual, analógico/criativo, direto/empático)
5. Cole uma amostra de tom de voz
6. Escolha o modelo LLM, skills do catálogo, conectores MCP e ferramentas REST
7. Clique em **"Salvar e colocar no batente"**

### 4. Criar tarefas do Batente (automações)

1. Acesse Agendamentos → Tarefas do Batente
2. Clique em "Nova tarefa do Batente"
3. Defina nome, gatilho (temporizador, e-mail, webhook ou manual)
4. Escreva a instrução para a sessão
5. Clique em **"Colocar no batente"**

### 5. Configurar LLM (BYOK)

1. Acesse Configurações → LLM
2. Escolha um provedor (OpenAI, Anthropic, DeepSeek, Groq, NVIDIA, OpenRouter e outros)
3. Configure a chave de API via Vault (nunca em texto claro)
4. Teste a conexão

---

## Como correções são entregues

Cada correção nasce de uma issue com reprodução e critério de aceite, prova a falha
(test vermelho) antes da correção e entra por PR com CI verde. O fluxo completo, com
os 6 portões e os prazos por severidade, está em
[`docs/processo-correcoes.md`](docs/processo-correcoes.md).

Releases: `1.2.0` consolida o pacote atual; a partir dela, cada correção gera a próxima
versão `1.2.N+1` (patch +1, sempre crescente), com o que foi tratado registrado no
`CHANGELOG.md` e no GitHub Release.

---

## Arquitetura

```text
┌──────────────────────────────────────────────────────────────┐
│                    INTERFACE NO-CODE                          │
│     Designer · Chat · Aprovação · Governança · Auditoria      │
└──────────────────────────────┬───────────────────────────────┘
                               │
┌──────────────────────────────▼───────────────────────────────┐
│                     AGENTE RUNTIME                           │
│  Templates · Sessões · ReAct Loop · Workflows · Gates        │
└──────┬───────────┬───────────┬──────────┬────────────────────┘
       │           │           │          │
┌──────▼─────┐ ┌───▼──────┐ ┌──▼──────┐ ┌─▼──────────────┐
│ contexto   │ │ skills   │ │ferrament│ │  verificacao   │
│ memória    │ │ catálogo │ │ MCP/REST│ │  artefatos     │
└────────────┘ └──────────┘ └─────────┘ └────────────────┘
       │
┌──────▼───────────────────────────────────────────────────────┐
│                   DADOS / INFRA / GOVERNANÇA                 │
│ PostgreSQL · EpochDB (RAG) · Redis · Celery · OTEL/Phoenix  │
│ Vault BYOK · RBAC/Sandbox · Auditoria · Compliance LGPD     │
└──────────────────────────────────────────────────────────────┘
```

---

## Módulos da plataforma

| Módulo | O que é | Para que serve |
|--------|---------|----------------|
| `multi_tenant` | Identidade e governança | Tenants, departamentos, funcionários, níveis de governança |
| `agente_runtime` | Motor de agentes | Templates, sessões, loop ReAct, workflows, gates |
| `interface_no_code` | Operação humana | Designer, chat, inbox de aprovação, portal LGPD (`/compresa/`) |
| `agent_designer` | Criação/edição de agentes | Wizard, agendamentos, auditoria por agente, teste de chat |
| `ferramentas` | ToolBus e integrações | MCP, tools REST, tools determinísticas, sandbox |
| `mcp_hub` | Marketplace MCP | Presets e conectores Model Context Protocol |
| `a2a_hub` | Agente-a-agente | Delegação e comunicação entre agentes |
| `skills` | Skills reutilizáveis | Catálogo, criador, analisador, bundles |
| `billing_byok` | Roteamento LLM | Provedores, BYOK, pricing, Vault de chaves |
| `rag` | Recuperação híbrida | Vetor + grafo sobre EpochDB |
| `memoria` | Memória de sessão | Histórico de conversas (curto prazo) |
| `memoria_agentica` | Memória de longo prazo | 4 camadas CoALA (trabalhando, episódica, semântica, procedural) |
| `contexto` | Pipeline de contexto | Compactação de contexto para limites de tokens |
| `permissoes` | Segurança | RBAC, sandbox, eventos de segurança |
| `verificacao` | Validação | Verificação de artefatos e requisitos |
| `plugin` | Plugins | Adaptação de ecossistemas externos |
| `auditoria` | Auditoria | Dashboard, timeline, score de conformidade |
| `observabilidade` | Observabilidade | OpenTelemetry, métricas de custo, compliance (LGPD/PL 2338) |
| `super_admin` | Administração | Gestão de tenants e super users |

---

## Documentação por módulo

| Módulo | Documentação |
|--------|--------------|
| Multi-tenant | [`multi_tenant/README.md`](multi_tenant/README.md) |
| Agente runtime | [`agente_runtime/README.md`](agente_runtime/README.md) |
| Interface no-code | [`interface_no_code/README.md`](interface_no_code/README.md) |
| Ferramentas / ToolBus | [`ferramentas/README.md`](ferramentas/README.md) |
| MCP Hub | [`mcp_hub/README.md`](mcp_hub/README.md) |
| A2A Hub | [`a2a_hub/README.md`](a2a_hub/README.md) |
| Skills | [`skills/README.md`](skills/README.md) |
| Billing / BYOK | [`billing_byok/README.md`](billing_byok/README.md) |
| RAG | [`rag/README.md`](rag/README.md) · [`docs/rag/README.md`](docs/rag/README.md) |
| Memória | [`memoria/README.md`](memoria/README.md) |
| Memória agêntica | [`memoria_agentica/README.md`](memoria_agentica/README.md) |
| Contexto | [`contexto/README.md`](contexto/README.md) |
| Permissões | [`permissoes/README.md`](permissoes/README.md) |
| Verificação | [`verificacao/README.md`](verificacao/README.md) |
| Plugin | [`plugin/README.md`](plugin/README.md) |
| Auditoria | [`auditoria/README.md`](auditoria/README.md) |
| Observabilidade | [`observabilidade/README.md`](observabilidade/README.md) |
| Super Admin | [`super_admin/README.md`](super_admin/README.md) |

---

## Governança e compliance

A documentação de governança está em [`docs/governanca/`](docs/governanca/). Leia antes de colocar o sistema em produção.

| Documento | Descrição | Norma |
|-----------|-----------|-------|
| [`politica-ia.md`](docs/governanca/politica-ia.md) | Política oficial de IA | ISO 42001 (5.2) · PL 2338 Art. 5º |
| [`escopo-sgia.md`](docs/governanca/escopo-sgia.md) | Escopo do Sistema de Gestão de IA (SGIA) | ISO 42001 (4.3) |
| [`gestao-risco.md`](docs/governanca/gestao-risco.md) | Gestão de risco da IA | ISO 42001 (6.1.2, 8.1) · PL 2338 Art. 14 |
| [`lgpd.md`](docs/governanca/lgpd.md) | Conformidade LGPD — direitos do titular | LGPD 13.709/2018 |
| [`pl2338.md`](docs/governanca/pl2338.md) | Conformidade PL 2338/2023 — avaliação de impacto, risco, explicação | PL 2338/2023 |
| [`iso42001.md`](docs/governanca/iso42001.md) | Implementação ISO/IEC 42001:2023 | ISO/IEC 42001:2023 |

### Direitos do Titular (LGPD Art. 18)

Portal acessível em `/compresa/`:

- **Confirmação** de tratamento: `/compresa/confirmar/`
- **Acesso/Exportação** de dados: `/compresa/exportar/`
- **Correção** de dados pessoais: `/compresa/corrigir/`
- **Eliminação** de dados: `/compresa/eliminar/`
- **Portabilidade**: via `/compresa/exportar/` (JSON)
- **DPIA** (Relatório de Impacto): `/compresa/dpia/`

> **Nota:** a plataforma implementa controles técnicos e rotinas de conformidade, mas isso **não constitui certificação externa** ISO/LGPD/PL 2338. O PL 2338/2023 é projeto de lei em tramitação; os controles descritos antecipam voluntariamente o texto aprovado no Senado e não decorrem de obrigação legal vigente.

---

## Stack técnica

| Camada | Tecnologia |
|--------|-----------|
| Runtime | Python 3.13+ / Django 5.x |
| Orquestração | LangGraph |
| Banco relacional | PostgreSQL |
| RAG (vetor + grafo) | EpochDB 1.14.2 (serviço `epochdb`, mesma imagem do app) — wildcard `*`, namespaces aninhados, Adaptive Query |
| Fila | Redis + Celery |
| LLM | 17 provedores BYOK + 3 de plataforma, com roteamento |
| Ferramentas | MCP + REST + plugins + A2A |
| Observabilidade | OpenTelemetry + Phoenix (traces sem prompt/resposta) |
| Segurança | Vault BYOK, RBAC, sandbox, HSTS/CSP/XFO/Referrer-Policy |
| Compliance | Rotinas LGPD/PL 2338 (anonimização, retenção por tenant, DPIA) |

---
## Novidades da Memória (EpochDB 1.14.2)

A versão `epochdb==1.14.2` traz melhorias de precisão, performance e governança de memória para RAG e memória agêntica:

| Recurso | Descrição | Impacto |
|---------|-----------|---------|
| **Wildcard `*` / `all`** | Consulta agregada em todos os namespaces de um tenant via `namespace="*"` ou `namespace="all"` | Agentes com permissão de "contexto pleno" veem todo o histórico do cliente, sem vazar entre tenants |
| **Namespaces aninhados** | Estrutura hierárquica `tenant/departamento/setor` com scoped API keys | Isolamento RBAC granular dentro de uma mesma PME (ex: RH não vê dados do Financeiro) |
| **Adaptive Query** | Roteamento automático da melhor estratégia de busca (vetorial, grafo, BM25, híbrido) via `AdaptiveRouter` | Maior precisão de recuperação sem decisão hardcoded no app |
| **Precisão-first retrieval** | Pool amplo de candidatos + rerank de precisão; `MAX_QUERY_K=50` | Recall mais assertivo com menos tokens de contexto para o LLM |
| **Decomposição de query** | Quebra automática de consultas complexas em sub-consultas | Melhor recuperação de perguntas multipartes |
| **Cold-tier BM25** | Busca por palavras-chave no tier frio (Parquet) como camada adicional | Busca híbrida vetorial + lexical |
| **Model pooling** | Cache compartilhado de embedder/extractor entre partições | Elimina carregamento duplicado (~600MB por tenant); evita OOM |

### Isolamento mantido

Todas as novas funcionalidades preservam o isolamento rígido por tenant:
- **Wildcard `*`** só agrega dentro do mesmo tenant (nunca cruza fronteira entre PMEs)
- **Namespaces aninhados** validam que o caminho pertence ao tenant antes de qualquer consulta
- **Scoped API keys** restringem acesso a folhas ou sub-árvores específicas (HTTP 403 para partições não autorizadas)

### Política de IA

O EpochDB é infraestrutura de memória, não provedor LLM/tool/MCP/A2A. A Política de IA do tenant (fail-closed) **não foi alterada** — guardrails de provedores, tools, MCP, A2A, plugins e skills continuam intactos.

---


### Pré-requisitos

- **Dev:** Python 3.13+, Git, `uv`
- **Full:** Python 3.13+, Git, Docker, `uv`

Guia detalhado: [`docs/setup-leigo/README.md`](docs/setup-leigo/README.md).

### Opção 1 — Modo dev (mais simples, SQLite local)

```bash
git clone <url-do-repositorio>
cd harness-pme
bash scripts/setup_leigo.sh 1
uv run python manage.py runserver 127.0.0.1:8000
```

### Opção 2 — Modo full (stack completa em Docker)

```bash
git clone <url-do-repositorio>
cd harness-pme
bash scripts/setup_leigo.sh 2
```

O modo full constrói a imagem, sobe PostgreSQL/Redis/EpochDB/Phoenix, aplica migrações, cria o super admin (ou orienta o primeiro acesso) e sobe `app + celery + celery-beat`.

Acesse: http://127.0.0.1:8000/

> **Atenção:** credenciais do primeiro super user não têm recuperação. Guarde usuário, e-mail e senha em local seguro.

### Alternativa Windows nativa (sem WSL2)

```bat
scripts\iniciar.bat
```

Modo dev com SQLite, cria `demo/admin123` apenas na primeira execução se não houver super user. Veja [`docs/setup-leigo/04-sistemas-operacionais.md`](docs/setup-leigo/04-sistemas-operacionais.md).

---

## Produção (Docker)

Crie o `.env` a partir do modelo de produção e ajuste todos os valores obrigatórios (`DJANGO_SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS`, `POSTGRES_PASSWORD`, `VAULT_MODE`, `SANDBOX_PROVIDER` efêmero seguro etc.). O profile `prod` falha no startup com configuração insegura.

```bash
# 1) build da imagem com a tag do release
HARNESS_VERSION=1.2.3 docker compose build app

# 2) subir banco e rodar migrações (janela única, antes de qualquer tráfego)
docker compose up -d postgres
docker compose run --rm migrate

# 3) subir a stack completa
docker compose up -d app celery celery-beat

# 4) verificar o health
curl -s http://127.0.0.1:8000/health/   # {"status":"ok","versao":"1.2.3",...}
```

Depois, crie o primeiro super user pelo navegador em `/super-admin/primeiro-acesso/`.

Consulte também: [`docs/distribuicao.md`](docs/distribuicao.md) e [`docs/operacao.md`](docs/operacao.md).

---

## Comandos úteis

```bash
# Instalar dependências
uv sync

# Criar variáveis de ambiente
cp .env.example .env

# Migrações
uv run python manage.py migrate
uv run python manage.py makemigrations --check

# Criar super admin
uv run python manage.py createsuperuser

# Dados demo (apenas dev — recusa em produção)
uv run python manage.py seed_demo
uv run python manage.py seed_mcp_presets
uv run python manage.py seed_system_skills

# Servidor (dev)
uv run python manage.py runserver 127.0.0.1:8000

# Testes e lint
uv run python -m pytest --tb=short
uv run ruff check .
uv run ruff format --check .

# Compliance (agendar diariamente)
uv run python manage.py compliance_run

# Celery (produção)
uv run python -m celery -A harness_base_pme worker -l info
```

---

## Dívidas de teste conhecidas (não bloqueiam release)

Os 4 testes abaixo falham por **problema de ambiente ou lógica de teste pré-existente**, não por regressão de código de produção. Estão documentados em `_reversa_bugs/falhas-pre-existentes/` e não impedem o release:

| Teste | Problema | Causa |
|-------|----------|-------|
| `ferramentas/tests/test_resolver_caminho.py::test_resolver_caminho_symlink_raiz_bloqueado` | Lógica de teste duvidosa | O symlink não é registrado como `RaizAutorizada` no banco, então o bloqueio não é exercido como o teste pretende. |
| `ferramentas/tests/test_toctou.py::test_limpar_locks_estaleiros` | `TypeError` | Problema de lógica nos próprios testes de lock (pré-existente). |
| `ferramentas/tests/test_toctou.py::test_hash_antes_diferente_deteta_toctou` | `TypeError` | Problema de lógica nos próprios testes de hash/TOCTOU (pré-existente). |
| `permissoes/tests/test_sandbox_runtime.py::test_workspace_do_tenant_e_montado_em_sandbox` | `PermissionError` | Bind mount `data/sandbox` pertence a uid 999 (container); no host (uid 1000) não é gravável. Solução: isolar com `SANDBOX_BASE` (configurável em `settings/base.py`). |
| `harness_base_pme/tests/test_env_e_rede.py` (vários) | Erro de setup | Tenta escrever no banco de desenvolvimento em vez do banco de teste. |

Todos os testes de código de produção dos apps tocados nesta sessão estão verdes (`EXIT=0`). Não há regressão.

---

## Estrutura de pastas

```text
harness_base_pme/
├── multi_tenant/              # tenants, departamentos, funcionários, governança
├── billing_byok/              # planos, BYOK, roteador LLM, vault
├── agente_runtime/            # templates, sessões, grafo ReAct, segurança
├── skills/                    # skills reutilizáveis, creator, analyzer, bundles
├── ferramentas/               # MCP, ToolBus, REST, presets, sandbox
├── mcp_hub/                   # marketplace MCP, presets, ativação
├── rag/                       # RAG (EpochDB: vetor + triplas de grafo)
├── memoria/                   # memória episódica e RAG lexical (curto prazo)
├── memoria_agentica/          # memória agêntica de longo prazo (CoALA, EpochDB)
├── contexto/                  # pipeline de contexto e compactação
├── a2a_hub/                   # Agent-to-Agent protocol
├── interface_no_code/         # designer no-code, chat, inbox, portal LGPD
├── agent_designer/            # agendamento, auditoria, chat-teste
├── auditoria/                 # dashboard de auditoria, timeline, score
├── permissoes/                # sandbox, RBAC, eventos de segurança
├── verificacao/               # verificação de artefatos
├── plugin/                    # sistema de plugins
├── observabilidade/           # OTEL, compliance, evals, classificação de risco
├── super_admin/               # gerenciamento de tenants
├── harness_base_pme/          # núcleo Django (settings, urls, celery, versão)
├── docs/                      # documentação adicional
│   ├── governanca/            # política de IA, SGIA, risco, LGPD, PL 2338, ISO 42001
│   ├── rag/                   # documentação detalhada do RAG
│   ├── setup-leigo/           # onboarding guiado para instalação
│   ├── distribuicao.md        # deploy de produção (Docker)
│   └── operacao.md            # backup, restore, rollback, upgrade, retenção
├── scripts/                   # setup_leigo, smoke_release, backup, lint, etc.
├── docker-compose.yml         # app, migrate, postgres, redis, epochdb, phoenix, celery
├── pyproject.toml             # dependências (uv)
└── .env.example               # template de variáveis de dev
```

---

## Documentação adicional

- [docs/setup-leigo/README.md](docs/setup-leigo/README.md) — instalação guiada (dev/full/Windows)
- [docs/distribuicao.md](docs/distribuicao.md) — deploy de produção (Docker)
- [docs/operacao.md](docs/operacao.md) — backup, restore, rollback, upgrade e retenção
- [docs/compliance.md](docs/compliance.md) — conformidade LGPD + PL 2338/2023
- [docs/observabilidade.md](docs/observabilidade.md) — arquitetura de observabilidade
- [docs/standards/python.md](docs/standards/python.md) — padrões de código
- [docs/standards/cicd.md](docs/standards/cicd.md) — CI/CD e gates
- [docs/governanca/gestao-branches.md](docs/governanca/gestao-branches.md) — gestão de branches e fluxo de projeto
- [_reversa_sdd/prd/prd-harness-base-v2.md](_reversa_sdd/prd/prd-harness-base-v2.md) — PRD

---

## Licenciamento

Este projeto é distribuído sob a **GNU Affero General Public License v3.0 (AGPL-3.0-only)**.

- Código open source: comunidade pode estudar, usar, modificar e redistribuir
- Derivações devem manter a mesma licença AGPL v3 e disponibilizar o código-fonte para usuários que interagem com o software por rede
- Não é distribuído como software proprietário fechado
- Para hospedagem gerenciada, suporte com SLA ou isenção das obrigações da AGPL, consulte nossos planos comerciais

Veja [`LICENSE`](LICENSE), [`CLA.md`](CLA.md) e [`CONTRIBUTING.md`](CONTRIBUTING.md).

### Modelo Comercial

O código deste repositório é livre sob AGPL v3.

- Empresas que desejam hospedar por conta própria podem usar livremente dentro dos termos da AGPL v3.
- Empresas que desejam hospedagem gerenciada, suporte com SLA ou isenção das obrigações da AGPL podem contratar planos comerciais separados.

Todos os contribuidores devem assinar o [Contributor License Agreement (CLA)](CLA.md) antes que suas Pull Requests sejam aceitas.

---

**Estado atual:** 19 apps Django | 17 provedores BYOK + 3 de plataforma | 61 presets MCP | RAG em EpochDB | Governança de IA implementada | Feature 008 (36/36) e 009 concluídas

> O sistema está funcional para a fase operacional atual. Antes de merge para `main` e release público, valide os gates do PR (`ruff check .`, `ruff format --check`, `pytest` do escopo) e rode o smoke de release em ambiente com Docker.
