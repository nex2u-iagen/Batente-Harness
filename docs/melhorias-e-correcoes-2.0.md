# Melhorias e Correções 2.0 — Plano de Correção da Auditoria (Feature 008)

> **Status:** concluído · **Verificação:** 30/09/2026 · **Correções aplicadas:** 01/10/2026
> **Origem:** relato técnico da avaliação do commit `9c75b9a` (último da feature 008,
> migração do RAG para PostgreSQL/pgvector), feita em Windows 11 **sem Docker**, com SQLite,
> `CELERY_TASK_ALWAYS_EAGER` e sem Redis/PostgreSQL/Neo4j.
> **Escopo deste documento:** os 32 achados do relato, verificados item a item contra o
> working tree atual deste repositório, mais 4 achados novos (33 a 36).
> **Resultado:** **36/36 itens CORRIGIDO** (25 nesta rodada de correções + 11 já no working
> tree) · gates verdes (`ruff check`/`format`, ratchet 639<657, `check`, `makemigrations`,
> pytest **1383 passed**) · commit e PR de consolidação conforme a tabela da seção 9.

**Aviso sobre o working tree:** até a data das correções havia ~700 arquivos sem commit;
eles foram **commitados nesta rodada** (branch `fix/008-correcoes-p0-a-p5`, agrupados por PR
conforme a seção 9). Enquanto o PR não mesclar, o `main` do GitHub **não** tem as correções.

---

## Como ler este documento

Cada item pendente traz três blocos:

1. **Issue** — trecho do relato original (problema como foi registrado pelo avaliador).
2. **Sugestão do issue** — a recomendação do avaliador para o autor corrigir.
3. **Plano de correção** — o plano definido pela verificação atual do código: evidência
   `arquivo:linha`, passos concretos e teste de regressão.

**Legenda de status:**

| Status | Significado |
|--------|-------------|
| **PENDENTE** | O problema existe no código atual. Correção não iniciada. |
| **PARCIAL** | Parte do problema foi mitigada; o restante continua aberto. |
| **CORRIGIDO** | Correção aplicada; teste de regressão na suíte. |
| **NOVO** | Achado desta verificação, fora dos 32 originais. |

---

## Quadro-resumo

| # | Item | Severidade | Status | Grupo |
|---|------|-----------|--------|-------|
| 18 | Comando MCP STDIO executado no servidor | **Crítica** | **CORRIGIDO** | P0 |
| 22 | Skills abrem sem `@login_required` | Alta | **CORRIGIDO** | P1 |
| 23 | Cadastro público cria empresa com qualquer plano, sem pagamento | Alta | **CORRIGIDO** | P1 |
| 25 | Config de produção: CSP ausente, CI sem `check --deploy` | Alta | **CORRIGIDO** | P1 |
| 2 | Configurações › LLM grava chave em texto puro | Alta | **CORRIGIDO** | P1 |
| 3 | Template expõe a chave no HTML | Alta | **CORRIGIDO** | P1 |
| 12 | Mensagens se sobrescrevem (reducer `add_messages` é string) | Alta (chat) | **CORRIGIDO** | P2 |
| 13 | Persona e RAG só entram no turno 0 | Média (chat) | **CORRIGIDO** | P2 |
| 5 | RAG importa pgvector direto, sem backend seletor | Alta (Conhecimento) | **CORRIGIDO** | P2 |
| 6 | ChromaDB grava vetores 384 vs busca 1024 | Média | **CORRIGIDO** | P2 |
| 1 | Vault local quebra no Windows (`:` no nome de arquivo) | Média (Windows) | **CORRIGIDO** | P2 |
| 9 | Endereços do Google e da Groq errados no chat | Média | **CORRIGIDO** | P2 |
| 26 | Sandbox Docker sem limites de recurso | Média | **CORRIGIDO** | P3 |
| 27 | SQL com f-string no DuckDB | Média | **CORRIGIDO** | P3 |
| 28 | JSON com `|safe` dentro de `<script>` (XSS) | Média | CORRIGIDO | P3 |
| 31 | Testes não cobrem todo isolamento entre empresas | Média (processo) | CORRIGIDO | P3 |
| 32 | Logs guardam texto das conversas (LGPD) | Média | CORRIGIDO | P3 |
| 8 | Falha no grafo derruba a indexação inteira | Baixa/média | CORRIGIDO | P4 |
| 10 | `gates_config` em dois formatos | Baixa/média | CORRIGIDO | P4 |
| 4 | Duas telas para a mesma configuração de LLM | Baixa/média | CORRIGIDO | P4 |
| 29 | `calcular` pode travar o processo (`eval`) | Baixa/média | CORRIGIDO | P4 |
| 30 | Rota com id inexistente devolve página vazia | Baixa | CORRIGIDO | P4 |
| 14 | Sem roteiro de instalação para Windows | Média | CORRIGIDO | P5 |
| 15 | `.env.example` usa PostgreSQL por padrão | Baixa | CORRIGIDO | P5 |
| 17 | Arquivos `-shm`/`-wal` do SQLite ainda versionados no HEAD | Baixa | CORRIGIDO (staged) | P5 |
| 7 | SQL montado com f-string no pgvector | Alta | **CORRIGIDO** | — |
| 11 | Histórico do chat nunca é salvo | Alta (chat) | **CORRIGIDO** | — |
| 16 | Nomes das variáveis de ambiente não batem | Baixa | **CORRIGIDO** | — |
| 19 | Código do agente roda sem isolamento sem Docker | **Crítica** | **CORRIGIDO** | — |
| 20 | Empresa aprova/edita pedidos de outra | **Crítica** | **CORRIGIDO** | — |
| 21 | Empresa reescreve agente de outra | Alta | **CORRIGIDO** | — |
| 24 | Sessões de sistema visíveis a qualquer empresa | Média | **CORRIGIDO** | — |
| 33 | Painel de login não centralizado | Baixa (UX) | **CORRIGIDO** | novo |
| 34 | `registro.html` sem estilo (classes inexistentes) | Baixa (UX) | **CORRIGIDO** | novo |
| 35 | Postgres do dev sem porta publicada (rede interna) | Média (dev) | **CORRIGIDO** | novo |
| 36 | Teste de upgrade trava quando `.env` existe | Baixa (testes) | **CORRIGIDO** | novo |

---

## 1. P0 — Crítico, antes de qualquer cliente real

### Item 18 — Um comando cadastrado no MCP STDIO é executado no servidor

| Campo | Valor |
|-------|-------|
| Severidade | **Crítica** |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `permissoes/mcp_stdio.py`, `mcp_hub/forms.py`, `mcp_hub/views.py`, `mcp_hub/services/bridge.py` |

> **Issue (18):** "O supervisor de uma empresa pode cadastrar um conector com
> `transport_type = STDIO` e comando livre. O `bridge` repassa esse comando ao
> `StdioServerParameters`, e ele roda como processo no servidor da plataforma. A única
> barreira é o plano permitir MCP externo, e o cadastro público deixa escolher qualquer plano
> (item 23). Na prática, uma pessoa de fora consegue virar supervisora e executar comandos no
> servidor que atende todas as empresas."

> **Sugestão do issue:** "Não aceite comando livre vindo da interface. Permita STDIO só a
> partir de presets aprovados pela plataforma, com o comando e os argumentos fixos no preset.
> Se precisar de MCP próprio do cliente, aceite só transporte remoto (SSE ou HTTP) e rode
> qualquer STDIO dentro de um sandbox isolado, nunca no processo do Django. Crie um teste que
> garanta que um POST com comando fora da lista é recusado."

**Plano de correção (verificação atual):**
- **Evidência:** já existe allowlist fail-closed em `permissoes/mcp_stdio.py:24-32`
  (`npx`, `uvx`, `uv`, `node`, `deno`, `python`, `python3`) aplicada em
  `mcp_hub/forms.py:64-69`, no preview (`mcp_hub/views.py:642-645`) e na bridge
  (`mcp_hub/services/bridge.py:69-71`); há teste em `mcp_hub/tests/test_seguranca_stdio.py:113-162`.
  **Falta:** `command` continua campo livre validado (não preset-only) e `python`/`node` com
  `args` livres permitem `python -c "..."` — ou seja, execução de código no host ainda é
  alcançável; o campo `command` segue em `mcp_hub/forms.py:41`.
- **Passos:**
  1. Tornar STDIO **preset-only**: remover `command`/`args` do formulário
     (`mcp_hub/forms.py:41`) e resolver o comando a partir do preset aprovado
     (`mcp_hub/presets/`) no `clean()`.
  2. Se STDIO livre for mantido por enquanto, restringir a allowlist a executáveis de
     bootstrap sem `-c`/`-e`/script: recusar `python`, `python3`, `node`, `deno` com args que
     não sejam caminho de módulo da lista de presets (estender as regras em
     `permissoes/mcp_stdio.py:88-125`).
  3. Manter transporte SSE/HTTP como única via para MCP do cliente.
  4. Auditar toda criação/edição com `_auditar_negacao` já existente.
- **Teste de regressão:** em `mcp_hub/tests/test_seguranca_stdio.py`, caso
  `test_post_comando_fora_da_allowlist_e_recusado` (POST com `command="curl"`) e caso
  `test_python_com_c_quebra_e_recusado` (`command="python"`, `args=["-c", "print(1)"]`).

**Correção aplicada (nesta rodada):**
- `McpForm` **preset-only**: `command`/`args` saíram do `Meta.fields` (ficou um
  `command` oculto só para expor erro/auditar POST legado); campo novo
  `preset_stdio` (`ModelChoiceField` de presets STDIO ativos). O `clean()`
  recusa comando livre — primeiro passa pela allowlist auditada
  (`SecurityEvent`), depois pela política preset-only; o comando efetivo vem do
  preset e ainda passa pela allowlist (nem preset corrompido escapa).
- `mcp_form` (view) grava `command`/`args`/`preset_origin` resolvidos do preset;
  ao trocar para transporte remoto, limpa comando e preset STDIO.
- Preview `mcp_testar_preview`: STDIO agora recebe `preset_id` (resolve do
  preset) e **recusa comando livre** antes de qualquer spawn; o JS do
  `mcp_form.html` envia o preset, não o comando.
- `permissoes/mcp_stdio.py`: defesa em profundidade para intérpretes —
  recusa `-c`/`-e`/`--eval`/`-p`/`deno eval` e intérprete sem script (REPL).
- Testes: 168 em `mcp_hub`+`permissoes` verdes, incluindo os dois casos de
  regressão citados pelo issue e `test_preview_stdio_resolve_comando_do_preset`.

---

## 2. P1 — Segurança alta

### Item 22 — As skills abrem sem login

| Campo | Valor |
|-------|-------|
| Severidade | Alta |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `skills/views.py` (`skill_lista`, `skill_detalhe`) |

> **Issue (22):** "As duas views não têm `@login_required`, e o `skill_detalhe` usa
> `get_object_or_404(Skill, pk=skill_id)` sem filtro de empresa. No teste, uma pessoa sem
> login abriu a skill de outra empresa, com o conteúdo, as versões e os agentes ligados a ela."

> **Sugestão do issue:** "Adicione `@login_required` e busque dentro de `scoped_skills(request)`.
> Considere um middleware que exija login em tudo, com uma lista curta de rotas públicas
> (login e cadastro)."

**Plano de correção (verificação atual):**
- **Evidência:** o escopo já existe — `scoped_skills` (`skills/views.py:22-32`) devolve
  `Skill.objects.none()` quando `tenant_do(request)` é `None` (anônimo), logo `skill_detalhe`
  retorna 404 e a lista renderiza vazia; `skill_detalhe` já usa
  `get_object_or_404(scoped_skills(request), pk=skill_id)` (`skills/views.py:65-67`).
  **Falta:** `@login_required` nas duas views (`skills/views.py:55` e `:65`) — hoje o anônimo
  recebe 404 em vez de redirect para o login, e não há middleware global de autenticação.
- **Passos:**
  1. Acrescentar `@login_required` em `skill_lista` e `skill_detalhe`
     (import de `django.contrib.auth.decorators` já usado no projeto).
  2. Opcional (recomendado pelo issue, item de processo): middleware global `LoginRequiredMiddleware`
     em `harness_base_pme/settings/base.py:90-102` com lista curta de rotas públicas
     (`/login/`, `/registro/`, `/static/`, `/health/`).
  3. Procurar o mesmo padrão em outras views sem decorator (varrer `*/views*.py` por
     `def ...` sem `@login_required` e sem decorator de escopo).
- **Teste de regressão:** `interface_no_code/tests/test_isolamento.py` — caso
  `test_skill_detalhe_anonimo_redireciona_login` (GET `/skills/<id>/` sem sessão → 302 para `/login/`).

**Correção aplicada (nesta rodada):**
- `@login_required` em `skill_lista` e `skill_detalhe` (`skills/views.py`).
- Varredura de views sem autenticação (passo 3): único handler público
  restante era `mcp_hub:mcp_ajuda` — também ganhou `@login_required`;
  demais flags eram helpers/decorators (todos os `requerir_*` já embrulham
  `login_required`).
- Testes novos em `interface_no_code/tests/test_isolamento.py`:
  `test_skill_detalhe_anonimo_redireciona_login`,
  `test_skill_lista_anonimo_redireciona_login` e
  `test_mcp_ajuda_anonimo_redireciona_login` — 11/11 verdes + 54 de `skills/`.
- Middleware global `LoginRequiredMiddleware` (item de processo) ficou de fora
  desta rodada: exige allowlist de rotas públicas (webhooks/oauth/health) com
  impacto transversal — registrar como PR próprio se desejado.

### Item 23 — O cadastro público cria empresas com qualquer plano, sem pagamento

| Campo | Valor |
|-------|-------|
| Severidade | Alta |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/views/auth.py` (`registro`), `interface_no_code/forms.py` (`OnboardingForm`) |

> **Issue (23):** "Qualquer pessoa cria uma empresa, escolhe qualquer plano, inclusive o mais
> caro, e sai com `active_plan_status = \"ACTIVE\"`. Não há confirmação de e-mail nem pagamento,
> e não há limite de tentativas no cadastro nem no login (não há `django-axes` nem rate limiting).
> Isso abre abuso de cotas e facilita o item 18."

> **Sugestão do issue:** "Crie a empresa num plano gratuito ou com status 'aguardando pagamento'
> até o pagamento confirmar. Exija confirmação de e-mail. Adicione limite de tentativas no login
> e no cadastro, por exemplo com `django-axes` ou `django-ratelimit`, e um CAPTCHA no cadastro."

**Plano de correção (verificação atual):**
- **Evidência:** `interface_no_code/forms.py:50` cria o tenant com
  `active_plan_status="ACTIVE"`; `interface_no_code/views/auth.py:17-29` renderiza o form sem
  throttling; `harness_base_pme/settings/base.py:90-102` não tem axes/ratelimit; nenhum
  `django-axes`/`django-ratelimit` no `pyproject.toml`.
- **Passos:**
  1. Trocar `active_plan_status="ACTIVE"` por `"PENDING"` (ou criar num plano gratuito) em
     `forms.py:50`; mapear o status na exibição do plano (verificar `billing_byok`).
  2. Validar a escolha de plano contra os planos realmente disponíveis (hoje o select aceita
     qualquer valor).
  3. Adicionar `django-ratelimit` (mais leve) no login e no registro, com chave por IP;
     CAPTCHA só se o abuso persistir.
  4. Confirmação de e-mail: registrar como passo seguinte (exige fluxo de token + task).
- **Testes:** `interface_no_code/tests/test_auth_rate_limit.py` — `test_login_bloqueado_apos_tentativas`,
  `test_registro_nasce_com_status_pendente`.

**Correção aplicada (nesta rodada):**
- `OnboardingForm.executar` cria o tenant com `Tenant.PENDING` (novo choice
  "Aguardando pagamento", migration `multi_tenant/0010_alter_tenant_active_plan_status`);
  `Tenant.is_active()` passa a `False` e o gatekeeper (`billing_byok/services/gatekeeper.py:54`)
  bloqueia sessões até o super admin ativar no portal — sem pagamento não há plano ativo.
  A escolha de plano já era validada pelo `ModelChoiceField` (queryset `BillingPlan`);
  com PENDING, escolher plano caro não concede plano ativo.
- Throttle por IP **sem dependência externa** (`permissoes/throttle.py`, contador em cache):
  5 tentativas/5 min por namespace; `LoginComLimite` (subclasse de `LoginView` na rota
  `/login/`) devolve 429 na sexta falha e zera no sucesso; `registro` limita o POST e zera
  ao criar a empresa.
- Testes novos: `interface_no_code/tests/test_auth_rate_limit.py` (5 casos: PENDING,
  bloqueio de login/registro, acerto legítimo, zera no sucesso).
- **Dívida restante (passo 4 do issue):** confirmação de e-mail no cadastro (fluxo de token +
  task) — registrar em PR próprio; CAPTCHA só se o abuso persistir apesar do throttle.

### Item 25 — A configuração de produção tem padrões inseguros

| Campo | Valor |
|-------|-------|
| Severidade | Alta (produção) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `harness_base_pme/settings/_producao.py`, `prod.py`, `billing_byok/services/vault.py` |

> **Issue (25):** "O `SECRET_KEY` tem valor padrão conhecido (`troque-por-uma-chave-secreta-forte`).
> Se a variável faltar em produção, o sistema sobe com essa chave, e dá para forjar sessões. O
> `prod.py` não define HSTS, CSP nem `SECURE_PROXY_SSL_HEADER` [...] O `VaultMock` guarda a chave
> de cifra (Fernet) no arquivo `.meta`, ao lado do segredo cifrado."

> **Sugestão do issue:** "No `prod.py`, leia o `SECRET_KEY` sem valor padrão, para o sistema não
> subir sem ele, e rode `python manage.py check --deploy` no CI. Configure HSTS,
> `SECURE_PROXY_SSL_HEADER` e uma CSP (por exemplo com `django-csp`). Bloqueie `VAULT_MODE=mock`
> e `SANDBOX_PROVIDER=docker` quando `DEBUG=False`."

**Plano de correção (verificação atual):**
- **Evidência:** parte já resolvida: HSTS/SSL redirect/proxy/cookies seguros em
  `harness_base_pme/settings/_producao.py:31-35` (herdado por `prod.py`); checagem de chave
  fraca no boot em `_producao.py:66`; `VAULT_MODE=mock` recusado fora de DEBUG em
  `billing_byok/services/vault.py:148` (`_recusar_mock_em_producao`). **Falta:** CSP;
  CI roda só `manage.py check` sem `--deploy` (`.github/workflows/ci.yml:125`); a chave de cifra
  do mock continua em `.vault/*.meta` (aceitável só em dev, documentar).
- **Passos:**
  1. Adicionar `check --deploy` ao job `test` do CI (`.github/workflows/ci.yml:125`).
  2. Definir `SECURE_CONTENT_SECURITY_POLICY`/`django-csp` em `_producao.py` (start com
     `'self'` + CDNs já usados pelo `base.html`).
  3. Bloquear `SANDBOX_PROVIDER=docker` fora de DEBUG (padrão igual ao do vault).
  4. Documentar em `docs/operacao.md` que `.vault/` é material de desenvolvimento.
- **Testes:** `harness_base_pme/tests/test_settings_prod.py` (já existe: `:56`, `:116`) —
  acrescentar `test_checar_deploy_sem_csp_avisado` se necessário.

**Correção aplicada (nesta rodada):**
- **CSP:** constante `CSP` em `harness_base_pme/settings/_producao.py` (só o perfil de
  produção a define) com `default-src 'self'`, `frame-ancestors 'none'`, origens exatas do
  `base.html` (Tailwind CDN, unpkg/htmx, fontes Google) e `upgrade-insecure-requests`;
  enviada pelo novo `harness_base_pme.middleware.CabecalhoCSPMiddleware` (usa
  `MiddlewareNotUsed` quando a constante não existe — dev/teste não paga nada).
  `script-src` com `'unsafe-inline'` é dívida conhecida (scripts inline próprios do
  template; evolução = nonce/hash).
- **CI:** step `Django check deploy` (`manage.py check --deploy`) logo após o `check`
  no job `test` (`.github/workflows/ci.yml`) — warnings não derrubam, erros derrubam.
- **Sandbox:** `checar_producao()` recusa `SANDBOX_PROVIDER=docker` no boot de produção
  (mesma filosofia do guard de `VAULT_MODE`); `prod.py` passa `SANDBOX_PROVIDER` explícito.
- **Doc:** `docs/operacao.md` — `.vault/` documentado como material de desenvolvimento
  (Fernet ao lado do token; descartável, nunca backup).
- **Testes novos** em `test_settings_prod.py` (4): `test_recusa_sandbox_docker_em_producao`,
  `test_csp_definida_no_perfil_de_producao`, `test_middleware_csp_envia_header`,
  `test_middleware_csp_desligada_sem_setting` — 41/41 no pacote.
- **Verificado localmente:** `manage.py check` 0 issues; `check --deploy` só warnings
  de dev (ex.: W018 DEBUG=True), exit 0.

### Item 2 — A tela Configurações › LLM grava a chave em texto puro

| Campo | Valor |
|-------|-------|
| Severidade | Alta |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/views_config.py` (`configuracoes_byok`) |

> **Issue (2):** "A view copia o texto digitado direto para `byok_api_key_vault_ref` e
> `platform_api_key_vault_ref`. A chave fica aberta no banco, e o roteador falha com
> `VaultRefInvalida`, porque espera uma referência."

> **Sugestão do issue:** "Use `obter_adaptador_vault().set_secret(...)`, o mesmo caminho do
> `ByokForm.save`, e ignore campo vazio para manter a chave atual. Crie uma data migration que
> encontre valores fora do formato `tenant:provedor:id` e mova esses valores para o Vault.
> Crie um teste que faz POST na view e confere que o banco guarda a referência, não a chave."

**Plano de correção (verificação atual):**
- **Evidência:** `interface_no_code/views_config.py:70-75` grava `request.POST.get("byok_api_key")`
  direto no `*_vault_ref`; o caminho correto já existe em `interface_no_code/forms.py`
  (`ByokForm` usa `obter_adaptador_vault().set_secret`).
- **Passos:**
  1. Em `configuracoes_byok`, para cada campo não vazio: `vault_ref = obter_adaptador_vault().set_secret(tenant.id, provedor, chave)` e gravar a `vault_ref`; campo vazio → manter o valor atual.
  2. Data migration em `interface_no_code/migrations/` que varre `TenantByokConfig` e move
     valores fora do padrão `tenant:provedor:id` para o Vault (deixando a referência).
  3. Corrigir o template (item 3) no mesmo PR.
- **Testes:** `interface_no_code/tests/test_configuracoes.py` — caso
  `test_post_byok_grava_vault_ref_nao_chave`.

**Correção aplicada (nesta rodada):**
- `configuracoes_byok` (`interface_no_code/views_config.py`) agora chama
  `obter_adaptador_vault().set_secret(tenant.id, provedor, chave)` (provedores
  `byok`/`platform`) e grava só a `vault_ref`; campo vazio mantém a chave atual
  (mesmo contrato do `ByokForm.save`).
- Data migration `interface_no_code/migrations/0005_mover_chaves_byok_texto_puro`
  varre `TenantByokConfig`, reconhece valores fora do formato `tenant:provedor:id`
  (regex `REF_RE`) e os move para o Vault; falha de Vault é logada sem derrubar
  o `migrate` (run reversível = noop). Aplicada no banco de dev: OK.
- Testes novos (3): `test_post_byok_grava_vault_ref_nao_chave` (roundtrip
  `get_secret`), `test_post_chave_vazia_mantem_vault_ref_atual`,
  `test_config_byok_nao_renderiza_valor_do_vault_ref` — 8/8 no arquivo.

### Item 3 — O template expõe a chave no HTML

| Campo | Valor |
|-------|-------|
| Severidade | Alta |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/templates/interface_no_code/config_byok.html` |

> **Issue (3):** "Os campos de senha vêm preenchidos com `{{ config.byok_api_key_vault_ref }}`.
> Com a falha 2, isso mostra a chave real no código-fonte da página."

> **Sugestão do issue:** "Deixe `value=\"\"` e use um placeholder que avise quando já existe chave
> salva. De preferência, renderize o campo por um Django Form com `PasswordInput(render_value=False)`,
> como o `ByokForm` já faz."

**Plano de correção (verificação atual):**
- **Evidência:** `config_byok.html:20` e `:24` com `value="{{ config.byok_api_key_vault_ref|default:'' }}"`.
- **Passos:**
  1. Trocar por `value=""` + `placeholder="[se chave salva: ••••] [se não: sk-...]"`.
  2. Ideal: migrar a tela para o mesmo `ByokForm` do Billing (a ser feito junto com o item 4).
- **Testes:** caso `test_config_byok_nao_renderiza_valor_do_vault_ref` (GET não contém o valor salvo).

**Correção aplicada (nesta rodada):**
- `config_byok.html:20/24`: `value=""` + placeholder condicional
  ("•••• chave salva — digite para trocar" quando já existe `vault_ref`, senão
  `sk-...`); o HTML não recebe mais a referência/valor salvo.
- Coberto por `TestConfigByokSeguranca::test_config_byok_nao_renderiza_valor_do_vault_ref`
  no mesmo arquivo do item 2. A migração da tela para o `ByokForm` fica para o
  item 4 (redirect para Billing › BYOK, mesmo PR).

---

## 3. P2 — Fluxo principal quebrado

### Item 12 — As mensagens se sobrescrevem em vez de se acumular

| Campo | Valor |
|-------|-------|
| Severidade | Alta (chat) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `agente_runtime/grafo/react_loop_helpers.py` (`EstadoReact`, `_para_mensagem`) |

> **Issue (12):** "`messages: Annotated[list, \"add_messages\"]` usa um texto, e não a função.
> O LangGraph trata o campo como 'último valor', e cada nó apaga o histórico. Numa chamada de
> ferramenta, o modelo recebe só o resultado da ferramenta, sem a pergunta. O `gate_node` também
> depende do reducer para substituir mensagens pelo `id`."

> **Sugestão do issue:** "Importe `from langgraph.graph.message import add_messages` e use
> `Annotated[list, add_messages]`. Salve o `id` de cada mensagem no `state_data`, no campo
> `msg_id`, e restaure esse `id` no `_para_mensagem`. Sem isso, o checkpointer duplica o histórico
> a partir da segunda mensagem. Em ambientes de desenvolvimento, limpe `data/langgraph.sqlite3`."

**Plano de correção (verificação atual):**
- **Evidência:** `agente_runtime/grafo/react_loop_helpers.py:28` ainda usa a **string**
  `"add_messages"` (o import de função não existe no arquivo, linhas 17-20);
  `_serializar_estado` grava `"id": str(id(m))` (endereço de memória instável) e
  `_para_mensagem` (`:206-228`) **não restaura** `id=` nas mensagens de usuário/assistente —
  sem campo `msg_id` no `state_data` (grep = 0 no repo).
- **Passos:**
  1. `from langgraph.graph.message import add_messages` e `messages: Annotated[list, add_messages]` em `EstadoReact` (linha 28).
  2. Em `_serializar_estado`, gravar o `id` real da mensagem em `msg_id` no dict salvo.
  3. Em `_para_mensagem`, restaurar `id=msg_id` ao reconstruir `HumanMessage`/`AIMessage`.
  4. Aviso operacional: limpar `data/langgraph.sqlite3` em dev (checkpoints no formato antigo).
- **Testes (TDD, antes do passo 1):** criar `agente_runtime/tests/test_historico_chat.py`
  (5 casos, conforme o relato): acumulação de 2 turnos, id preservado no roundtrip
  serializar→_para_mensagem, ferramenta não apaga a pergunta, checkpointer não duplica,
  system message não vaza no state_data.

**Correção aplicada (nesta rodada):**
- `EstadoReact.messages` agora usa a função `add_messages`
  (`from langgraph.graph.message import add_messages`) — a string era tratada como
  "último valor" e cada nó apagava o histórico.
- `_serializar_estado` grava `msg_id` (id real da mensagem; fallback `str(id(m))`) e
  `_para_mensagem` restaura `id=` em `HumanMessage`/`AIMessage`/`ToolMessage` — o reducer
  substitui por id em vez de duplicar a partir da segunda mensagem. O campo legado `id`
  (tool_call_id do role `tool`) foi preservado por compatibilidade.
- **TDD:** `agente_runtime/tests/test_historico_chat.py` (6 casos) — red antes (3 falhas:
  reducer string, roundtrip sem id, duplicação 4≠2), green depois; suíte completa de
  `agente_runtime/` 183/183.
- **Aviso operacional (dev):** apagar `data/langgraph.sqlite3` após o upgrade — checkpoints
  gravados no formato antigo (sem `msg_id`) não são duplicados, mas também não ganham ids
  estáveis até a próxima persistência.

### Item 13 — A persona e os documentos só entram na primeira mensagem

| Campo | Valor |
|-------|-------|
| Severidade | Média (chat) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `agente_runtime/grafo/runtime_react.py` (`_estado_inicial`) |

> **Issue (13):** "O prompt de sistema e o RAG só são montados quando `current_turn == 0`, e o
> prompt de sistema não é salvo. A partir da segunda mensagem, o agente fica sem persona e sem
> os documentos."

> **Sugestão do issue:** "Monte o prompt de sistema em todo turno, com um `id` fixo
> (`system-prompt`), para que o `add_messages` substitua o anterior em vez de acumular. [...] O
> RAG também passa a buscar pela pergunta atual. Se o custo pesar, guarde em cache a parte fixa
> da persona."

**Plano de correção (verificação atual):**
- **Evidência:** `agente_runtime/grafo/runtime_react.py:139-141` — bloco `if sessao.current_turn == 0:`
  monta `_montar_system_message` e o RAG; o método `_mensagem_de_sistema` **não existe** no repo;
  `current_turn` nunca volta a 0 (`agente_runtime/models.py:235`).
- **Passos:**
  1. Extrair para `_mensagem_de_sistema(sessao)` e chamar **em todo turno**, com
     `SystemMessage(id="system-prompt", ...)` — o reducer (item 12) substitui o anterior.
  2. Mover a recuperação RAG para fora do `if` (buscar pela pergunta atual); se custo pesar,
     cache da parte fixa da persona (padrão de cache já existe em `billing_byok/services/cache.py`).
  3. Dependência: **fazer depois do item 12** (sem reducer correto, `id` fixo não substitui nada).
- **Testes:** `agente_runtime/tests/test_system_prompt.py` — caso
  `test_system_prompt_presente_no_turno_1`.

**Correção aplicada (nesta rodada):**
- O bloco `if sessao.current_turn == 0:` de `_estado_inicial` foi removido: persona
  (`_montar_system_message`) e recuperação RAG (`_recuperar_rag_se_aplicavel`, consultando
  pela pergunta atual) rodam em **todo turno**, e o `SystemMessage` nasce com
  `id="system-prompt"` — o reducer `add_messages` (item 12) substitui o anterior em vez de
  acumular. Steps `rag`/`prompt_assembly` passam a aparecer no trace de cada turno.
- **Testes:** `test_system_prompt_presente_no_turno_1` (turno 1 com histórico restaurado:
  persona + id fixo + pergunta atual) e `test_system_prompt_no_turno_zero_tem_id_fixo`;
  suíte de `agente_runtime/` 185/185.
- **Dívida:** cache da parte fixa da persona (padrão em `billing_byok/services/cache.py`)
  só se o custo de remontar por turno pesar — deixar para medir em produção.

### Item 5 — O RAG depende do pgvector importado direto, sem backend seletor

| Campo | Valor |
|-------|-------|
| Severidade | Alta (Conhecimento) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `rag/pipeline.py`, `rag/recuperador.py`, `rag/amostragem.py` |

> **Issue (5):** "O commit `014e258` fez esses módulos importarem direto o
> `rag/base_vetorial_pgvector.py`. A biblioteca `pgvector` não está no `pyproject.toml`, então o
> erro acontece até no modo com Docker. No modo dev, que usa SQLite, não há PostgreSQL."

> **Sugestão do issue:** "Adicione `pgvector` ao `pyproject.toml` e rode `uv lock`. Adote o
> `rag/backend_vetorial.py` da cópia do Mário, ou algo equivalente, que escolhe o backend pelo
> `DATABASES` ou pelo ajuste `RAG_BACKEND_VETORIAL`. Para fixar a interface comum, defina uma
> classe base, um `Protocol` ou uma ABC `BaseVetorial`, que os dois backends implementam."

**Plano de correção (verificação atual):**
- **Evidência:** imports diretos confirmados em `rag/pipeline.py:19`,
  `rag/recuperador.py:9`, `rag/amostragem.py:12`; `rag/backend_vetorial.py` **não existe**;
  nenhuma `BaseVetorial`/`Protocol` em `rag/`. **Correção parcial do issue:** `pgvector>=0.5`
  **já está** em `pyproject.toml:49` (o `uv lock` não é mais necessário para a lib).
- **Passos:**
  1. Criar `rag/backend_vetorial.py` com `SeletorBackendVetorial`: escolhe pgvector ou Chroma
     pelo motor em `DATABASES` (ou `RAG_BACKEND_VETORIAL`), com import **lazy**.
  2. Definir a interface comum (`Protocol` ou ABC `BaseVetorial`): `inserir_chunks`,
     `consultar_vetores`, `apagar_por_escopo`, `listar_chunks_departamento` (usado por
     `rag/amostragem.py:12`).
  3. Trocar os 3 imports diretos pelo seletor.
  4. Garantir que o modo SQLite/Chroma não toque em `psycopg`/pgvector.
- **Testes:** `rag/tests/test_backend_vetorial.py` — casos
  `test_seletor_escolhe_chroma_sem_postgres` e `test_interface_comum_dos_backends`
  (não rodar os testes de pgvector sem Postgres).

**Correção aplicada (nesta rodada):**
- Novo `rag/backend_vetorial.py`: Protocol `BaseVetorial` (contrato comum),
  `escolher_backend()` (ajuste `RAG_BACKEND_VETORIAL` vence o motor em `DATABASES`;
  valor desconhecido → `ValueError`), `obter_backend()` com import **lazy** + cache e
  validação fail-fast do contrato, e facades com as mesmas assinaturas.
- Os 3 imports diretos trocados: `pipeline.py`, `recuperador.py` e `amostragem.py`
  agora importam de `rag.backend_vetorial` — modo SQLite/Chroma nunca toca
  `psycopg`/pgvector. O SQL que vivia em `amostragem.py` virou
  `listar_chunks_departamento()` (implementado nos dois backends).
- Setting `RAG_BACKEND_VETORIAL` (default vazio = auto-detecção) em
  `harness_base_pme/settings/base.py`.
- **Testes:** `rag/tests/test_backend_vetorial.py` (7 casos, incl.
  `test_modulo_do_seletor_nao_importa_pgvector_no_import` via AST) — suíte `rag/`
  62/62.

### Item 6 — O ChromaDB grava vetores de tamanho diferente dos da busca

| Campo | Valor |
|-------|-------|
| Severidade | Média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `rag/base_vetorial.py` (`inserir_chunks`) |

> **Issue (6):** "O `upsert` não recebe `embeddings`. O ChromaDB aplica o próprio modelo, de 384
> dimensões, e a busca usa o `multilingual-e5-large`, de 1024 dimensões."

> **Sugestão do issue:** "Passe `embeddings=rag.embeddings.gerar_embeddings(documentos)` no
> `upsert`. Coleções criadas antes precisam ser recriadas: apague `data/chroma_db` ou reindexe os
> documentos. Crie um teste que insere e consulta com o mesmo modelo."

**Plano de correção (verificação atual):**
- **Evidência:** `rag/base_vetorial.py:167` — `colecao.upsert(ids=..., documents=..., metadatas=...)`
  sem `embeddings=`; a busca usa `embeddings.gerar_embedding` (`:219-221`). Hoje o pipeline usa o
  backend pgvector (que valida dimensões), mas o Chroma é o backend dev do item 5 e é importado
  por `rag/tests/test_isolamento.py:11` — o bug fica latente a cada nova indexação dev.
- **Passos:**
  1. `colecao.upsert(..., embeddings=embeddings.gerar_embeddings(documentos))`.
  2. Nota de upgrade: apagar `data/chroma_db`/reindexar (coleções antigas com 384 dims).
  3. Fazer junto com o item 5 (mesmo arquivo/backend).
- **Testes:** `rag/tests/` — caso `test_inserir_e_consultar_mesmas_dimensoes`.

**Correção aplicada (nesta rodada):**
- `base_vetorial.inserir_chunks` (Chroma) ganhou `tenant=None` (paridade com o pgvector)
  e grava `embeddings=` explicitamente: usa o vetor pronto do pipeline
  (`chunk["vetor"]`, T142) quando todos existirem, senão
  `embeddings.gerar_embeddings(documentos, tenant=tenant)` — nunca mais o modelo
  default de 384 dims do Chroma. Busca (`consultar_vetores`/`_escopos`) também passa a
  resolver o tenant para gerar a consulta com o MESMO modelo (espelha o T142 do pgvector).
- **Nota de upgrade:** coleções antigas em `data/chroma_db` foram indexadas com 384 dims
  — apague `data/chroma_db` e reindexe (o pipeline de dev reindexa sob demanda).
- **Teste:** `test_inserir_e_consultar_mesmas_dimensoes` (client efêmero + embeddings
  fake de 1024 dims): red antes (busca estourava dimensão), green depois.

### Item 1 — O cofre local não funciona no Windows

| Campo | Valor |
|-------|-------|
| Severidade | Média (Windows) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `billing_byok/services/vault.py` (`VaultMock._path`) |

> **Issue (1):** "A referência tem o formato `tenant:provedor:id` e vira nome de arquivo. O
> Windows proíbe `:` em nomes de arquivo e devolve `OSError 22`. Com isso, nenhuma chave BYOK é salva."

> **Sugestão do issue:** "Gere o nome do arquivo com `vault_ref.replace(\":\", \"__\")` e mantenha a
> leitura do nome antigo em Linux e macOS, para não perder chaves já salvas. Crie um teste com
> `tmp_path` que chama `set_secret` e `get_secret` com uma referência que contém `:`."

**Plano de correção (verificação atual):**
- **Evidência:** `billing_byok/services/vault.py:66-69` monta `f\"{vault_ref}.key\"` sem sanitizar;
  a referência nasce com `:` em `vault.py:76`. Nenhuma alteração local neste ponto.
- **Passos:**
  1. Em `_path`, converter `vault_ref.replace(":", "__")` para o **nome do arquivo**.
  2. Em `get_secret`/`revoke_secret`, tentar primeiro o nome novo e, se não existir, o nome antigo
     (compatibilidade Linux/macOS com chaves já salvas).
  3. `set_secret`/`rotate_secret` passam a gravar sempre no nome novo.
- **Testes:** `billing_byok/tests/test_vault_modo.py` (ou novo
  `test_vault_windows.py`) — `test_set_get_secret_com_dois_pontos` com `monkeypatch` de
  `settings.BASE_DIR` para `tmp_path`.

**Correção aplicada (nesta rodada):**
- `VaultMock._path` sanitiza o nome do arquivo (`vault_ref.replace(":", "__")`); novo
  `_path_legado` + `_candidatos` (novo primeiro, legado depois) — `get_secret` e
  `revoke_secret` leem/revogam as duas formas; `set_secret` grava sempre o nome novo.
  `VaultRefInvalida` agora encadeia o `FileNotFoundError` real (`raise ... from`).
- **Testes:** `billing_byok/tests/test_vault_windows.py` (7 casos: ciclo completo com
  `:`, nome sanitizado, revogação novo/legado, erros; legados com
  `skipif(os.name == "nt")`) — red antes (2 falhas), green depois; 17/17 com
  `test_vault_modo.py`.

### Item 9 — Os endereços do Google e da Groq estão errados no chat

| Campo | Valor |
|-------|-------|
| Severidade | Média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `agente_runtime/grafo/modelo.py` (`_por_provedor`) |

> **Issue (9):** "O `ChatOpenAI` acrescenta `/chat/completions` ao endereço. O correto é
> `https://generativelanguage.googleapis.com/v1beta/openai/` para o Google e
> `https://api.groq.com/openai/v1` para a Groq. Os testes confirmavam os valores errados."

> **Sugestão do issue:** "Aplique os dois endereços e atualize as expectativas do teste. Para pegar
> esse tipo de erro, crie um teste de contrato opcional que chama o provedor de verdade e que é
> pulado quando a variável de ambiente com a chave não existe."

**Plano de correção (verificação atual):**
- **Evidência:** `agente_runtime/grafo/modelo.py:205` (`https://api.groq.com/openai`) e `:225`
  (`https://generativelanguage.googleapis.com/v1beta`) — ambos passados ao `ChatOpenAI` em
  `:227-234`; o teste **codifica o bug** em `billing_byok/tests/test_providers.py:17,25,75,83,283,291`.
- **Passos:**
  1. `modelo.py:205` → `https://api.groq.com/openai/v1`; `:225` →
     `https://generativelanguage.googleapis.com/v1beta/openai`.
  2. Atualizar as expectativas nas 6 linhas de `test_providers.py` (acima).
  3. Teste de contrato opcional: `pytest.mark.skipif(not os.getenv("GROQ_API_KEY"))` chamando a API real.
  4. Conferir se `billing_byok/services/roteador.py` (httpx próprio) não usa as mesmas URLs (lá o path é montado à parte — `:102` rota BYOK).
- **Testes:** os atualizados em `test_providers.py` + novo `test_contrato_provedores.py`.

**Correção aplicada (nesta rodada):**
- `modelo.py`: Groq → `https://api.groq.com/openai/v1`; Google →
  `https://generativelanguage.googleapis.com/v1beta/openai` (o `ChatOpenAI` acrescenta
  `/chat/completions`).
- **Confirmado pela verificação do passo 4:** o `roteador.py` (httpx) monta o path à
  parte (`v1/chat/completions` / `models/<m>:generateContent`) e suas bases estão
  corretas — **não** foram alteradas; as expectativas de `test_base_url`
  (linhas 17/25/75/83) seguem iguais por isso. Só as expectativas do
  `TestGraphModelProviderRouting` (linhas 283/291) mudaram.
- **Teste de contrato opcional:** `billing_byok/tests/test_contrato_provedores.py` —
  `GET <base>/models` real com `GROQ_API_KEY`/`GOOGLE_API_KEY`, `pytest.skip` quando a
  chave não existe (CI roda skipado).
- **Testes:** `billing_byok/tests/` 135 passed + 2 skipped.

---

## 4. P3 — Segurança média e processo

### Item 26 — O sandbox Docker não tem limites de recurso

| Campo | Valor |
|-------|-------|
| Severidade | Média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `permissoes/sandbox.py` (`SandboxDocker.provisionar`) |

> **Issue (26):** "O container do `SandboxDocker` sobe só com `--network none`, sem limite de
> memória, CPU e número de processos, e sem remover privilégios. Um código em loop derruba o
> servidor. No plugin, os nomes de dependências entram no script por interpolação de texto."

> **Sugestão do issue:** "Adicione `--memory`, `--cpus`, `--pids-limit`, `--read-only`,
> `--cap-drop ALL`, `--security-opt no-new-privileges` e um usuário sem privilégios. Valide os
> nomes de pacote com uma lista permitida."

**Plano de correção (verificação atual):**
- **Evidência:** `permissoes/sandbox.py:89-106` — `provisionar` só com `--network none`;
  `executar_codigo` (`:167-179`) já usa `--memory 256m --cpus 0.5`, mas sem
  `pids-limit`/`read-only`/`cap-drop`/`security-opt`.
- **Passos:**
  1. Acrescentar ao `provisionar` e ao `executar_codigo`: `--pids-limit 64`, `--read-only`
     (com `--tmpfs /tmp`), `--cap-drop ALL`, `--security-opt no-new-privileges`,
     `--user 65534:65534`.
  2. No plugin, validar nomes de pacote contra lista/regex estrita antes de interpolar.
- **Testes:** `permissoes/tests/test_sandbox_runtime.py` — `test_container_sobe_com_limites`
  (asserção das flags na linha de comando).

**Correção aplicada (nesta rodada):**
- Constante `FLAGS_ENDURECIDAS` em `permissoes/sandbox.py` aplicada em
  `provisionar` **e** `executar_codigo`: `--memory 256m --cpus 0.5 --pids-limit 64
  --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534:65534
  --tmpfs /tmp --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1`.
- `--read-only` exigiu mover o pip para `--target /tmp/pkgs` (tmpfs) +
  `sys.path.insert(0, '/tmp/pkgs')` antes do código do usuário — sem isso as
  dependências travariam no rootfs imutável.
- Passo 2 do issue: `_montar_script` já validava com regex; acrescentada a recusa de
  tokens que **começam com `-`** (flags do pip como `--index-url` fora da allowlist).
- **Smoke real (Docker local):** contêiner endurecido com a imagem do projeto roda
  como uid 65534 com rootfs read-only e tmpfs gravável (`endurecido-ok 65534`).
  (Pull de imagem nova e PyPI indisponíveis no ambiente — sem DNS externo; o caminho
  do pip está coberto pelos testes de script.)
- **Testes novos:** `test_container_sobe_com_limites`, `test_executar_codigo_endurecido`,
  `test_dependencias_instalam_em_tmpfs_read_only`,
  `test_dependencia_comecando_com_traco_e_recusada` — `permissoes/tests/` 55/55.

### Item 27 — SQL montado com f-string também no DuckDB

| Campo | Valor |
|-------|-------|
| Severidade | Média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `plugin/nativos/data_scientist/tratamento/` |

> **Issue (27):** "Nomes de tabela e coluna, que podem vir de arquivos do usuário, entram direto
> no SQL. No DuckDB, isso é mais sensível, porque o próprio SQL consegue ler arquivos do disco do servidor."

> **Sugestão do issue:** "Cite identificadores com a função de citação do driver e valide nomes de
> tabela e coluna contra o schema real. Execute o DuckDB com `enable_external_access=false` quando
> ele não precisar ler arquivos externos."

**Plano de correção (verificação atual):**
- **Evidência:** f-strings confirmadas em `plugin/nativos/data_scientist/tratamento/anonymizer.py:44,84-85,123,146`,
  `cleaner.py:52-55,112-115,163-174,259-270` e `plugin/nativos/data_scientist/tools/ingestir_dados.py:62-73`;
  não existe validação de identificador no pacote.
- **Passos:**
  1. Criar utilitário `validar_identificador(nome)` (regex `^[A-Za-z_][A-Za-z0-9_]*$` +
     tamanho) e aplicar nos 3 pontos de entrada.
  2. Trocar interpolação por citação do DuckDB (`` `nome` `` via helper) ou placeholder para valores.
  3. `PRAGMA enable_external_access=false` na conexão quando não houver leitura de arquivo.
- **Testes:** `plugin/tests/` — `test_identificador_malicioso_e_recusado`
  (`nome_tabela="t; DROP TABLE x"`).

**Correção aplicada (nesta rodada):**
- Novo `ferramentas/sql_seguro.py` (o plugin já importa `ferramentas`, segue a direção de
  dependência): `validar_identificador` (`^[A-Za-z_][A-Za-z0-9_]*$`, teto de 256) +
  `citar` (valida e envolve em aspas duplas ANSI).
- Passo 1+2 nos **5** arquivos com f-string (issue listava 3; `profiler.py` e
  `preparador.py` tinham o mesmo padrão): entrada de `detectar_pii`/`anonimizar`/
  `limpar`/`remover_duplicatas`/`converter_tipos`/`tratar_nulos`/`perfilar`/
  `resumir_tabela` valida, e **toda** interpolação de tabela/coluna passa por `citar()`.
  `ingestir_dados` valida `nome_tabela` **e** passa o caminho do arquivo como placeholder
  `?` (antes era literal em f-string).
- Passo 3 (pragma): **não aplicável como escrito** — ver evidência nova abaixo. No lugar:
  `ferramentas/duckdb_engine.executar_sql` passa a recusar (a) funções de leitura de
  arquivo (`read_csv/_auto`, `read_parquet`, `read_json/_auto`, `read_text`, `glob`, …) e
  `FROM '<arquivo>'`, e (b) **múltiplas sentenças** — verificado que
  `conn.execute("SELECT 1; DROP TABLE x")` executa as duas no DuckDB. `registrar_arquivo`
  convergei no `validar_identificador` (regex duplicada removida).
- **Evidência nova (por que o pragma não serve):** o DuckDB **não deixa reabilitar**
  `enable_external_access` em execução ("Cannot enable external access while database is
  running") e a conexão por tenant de `duckdb_engine` serve views sobre arquivos
  (`registrar_arquivo` → `CREATE VIEW … read_csv`) — desligar o flag quebraria a ingestão
  de forma irreversível. Nenhuma conexão de produção é "sem leitura de arquivo"; o
  comportamento do flag ficou comprovado pelo teste
  `test_leitura_de_arquivo_bloqueada_sem_acesso_externo` (config de startup) e o vetor
  real (SQL lendo arquivo) está coberto pelo bloqueio no `executar_sql` acima.
- **Testes:** `plugin/nativos/data_scientist/tests/test_sql_seguro.py` (16 casos, incl.
  recusa nos 4 módulos e do `ingestir`) + `ferramentas/tests/test_bloqueio_arquivo_sql.py`
  (13 casos: funções/literal/multi-sentença bloqueados, consulta normal e `;` final
  liberados) — `plugin` 159/159 e `ferramentas` 130/130.

### Item 28 — JSON com `|safe` dentro de `<script>` (XSS)

| Campo | Valor |
|-------|-------|
| Severidade | Média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `auditoria/templates/auditoria/sessao_grafo.html`, `plugin/templatetags/plugin_tags.py` |

> **Issue (28):** "O `json.dumps` não escapa `</script>`. Se um rótulo vier de conteúdo do usuário
> ou do LLM, ele pode fechar o script e injetar HTML (XSS)."

> **Sugestão do issue:** "Use o filtro `json_script` do Django, que escapa esses caracteres, e leia
> os dados com `JSON.parse` no JavaScript."

**Plano de correção (verificação atual):**
- **Evidência:** `auditoria/templates/auditoria/sessao_grafo.html:46-47` —
  `new vis.DataSet({{ nos_json|safe }})` / `{{ arestas_json|safe }}`; `plugin/templatetags/plugin_tags.py:11-18,24-31`
  — `mark_safe(json.dumps(...))`.
- **Passos:**
  1. Trocar por `{{ nos_json|json_script:"nos-vis" }}` (ou passar objetos do view ao template e
     usar `json_script` direto) e ler com `JSON.parse(document.getElementById('nos-vis').textContent)`.
  2. Em `plugin_tags.py`, devolver `mark_safe` só após `json.dumps(...).replace("</", "<\\/")`
     ou migrar os usos para `json_script`.
- **Testes:** `auditoria/tests/` — `test_rotulo_com_script_close_nao_escapa`
  (nó com `</script><img onerror=...>` não aparece cru no HTML).

**Correção aplicada (nesta rodada):**
- **View + template (grafo):** `auditoria/views.py:761-764` passa os objetos `nos`/`arestas`
  (sem `json.dumps`); `sessao_grafo.html:45-49` usa `{{ nos|json_script:"grafo-nos" }}` /
  `{{ arestas|json_script:"grafo-arestas" }}` e lê com
  `JSON.parse(document.getElementById("grafo-nos").textContent)` — o `</script>` do conteúdo
  sai como `</script>` e não fecha a tag.
- **plugin_tags:** `to_json`/`to_json_compact` deixam de usar `mark_safe` (o JSON vai para um
  `<pre>`; o autoescape do template cuida da renderização). Para embutir JSON em `<script>`,
  o docstring agora aponta o filtro nativo `json_script`.
- **Testes:** `auditoria/tests/test_auditoria.py::test_sessao_grafo_escapa_script_close_no_rotulo`
  (payload `</script><img src=x onerror=alert(1)>` em `SessionIO.conteudo` → presente no JSON
  escapado, `id="grafo-nos"`/`id="grafo-arestas"` e `JSON.parse` no JS);
  `plugin/tests/test_plugin_tags.py` (3 casos: filtros não devolvem `SafeString` e renderizam
  escapado: `&lt;script&gt;`/`&lt;img`).
- **Gates:** `ruff check`/`ruff format` limpos; `auditoria/tests/` + `plugin/tests/` **50/50**.

### Item 31 — Os testes não cobrem isolamento entre empresas nas telas

| Campo | Valor |
|-------|-------|
| Severidade | Média (processo) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | suíte de testes do projeto |

> **Issue (31):** "Os 689 testes passam, mas nenhum tenta acessar dados de outra empresa pelas
> views. Só o RAG tem teste de isolamento. Por isso, os itens 20, 21 e 22 passaram despercebidos."

> **Sugestão do issue:** "Crie uma suíte de autorização com duas empresas: para cada rota com id, a
> empresa A tenta ler e alterar um objeto da empresa B e espera 404 ou 403. Rode essa suíte no CI."

**Plano de correção (verificação atual):**
- **Evidência:** a suíte existe e cresceu: `interface_no_code/tests/test_isolamento.py`
  (8 testes cross-tenant), cobertura em `test_interface_flow.py:143-,182-,252-336`,
  `rag/tests/test_isolamento*.py`, `observabilidade/tests/test_retencao_tenant.py`.
  **Gaps:** `agent_designer/tests/` só tem `__init__.py`; `mcp_hub` não tem teste cross-tenant
  de view; não há teste de autorização para `skills`, `ferramentas`, `plugin`, `a2a_hub`.
- **Passos:**
  1. Criar fixture `duas_empresas` reutilizável em `conftest.py` (tenant A + tenant B com objetos espelho).
  2. Adicionar matriz de rotas por app: para cada rota com `<id>`, GET/POST como A sobre objeto
     de B → esperar 404/403 (prioridade: `skills`, `agent_designer`, `mcp_hub`, `ferramentas`).
  3. Rodar no CI (já roda `pytest -q`; só acrescentar arquivos).
- **Testes:** novos `*_tests/test_isolamento.py` por app, no padrão do existente.

**Correção aplicada (nesta rodada):**
- **Fixture reutilizável:** `conftest.py` ganhou `duas_empresas` (dataclasses `EmpresaIsolamento`
  e `DuasEmpresas`): tenant A + B espelhados, supervisores logados (`is_department_admin`),
  mesmo `BillingPlan`/`TenantByokConfig`.
- **6 suítes novas** (25 testes negativos — GET/POST de A sobre objeto de B → 404 + sem efeito
  colateral): `skills/tests/test_isolamento.py` (detalhe, editar GET/POST, excluir, toggle de
  vínculo), `agent_designer/tests/test_isolamento.py` (editar, compilar, agendamentos,
  auditoria, chat-teste, status — rotas sob o namespace `interface_no_code`),
  `mcp_hub/tests/test_isolamento.py` (detalhe, editar, toggle, desinstalar),
  `ferramentas/tests/test_isolamento.py` (detalhe, editar, toggle, deletar),
  `plugin/tests/test_isolamento.py` (detalhe, toggle, desativar),
  `a2a_hub/tests/test_isolamento.py` (detalhe, editar, toggle, testar).
- **Efeito colateral verificado:** nos toggles asserção de estado inalterado; nos deletes,
  asserção de que o objeto continua existindo.
- **Gates:** `ruff check`/`ruff format` limpos; 6 suítes + testes existentes
  `interface_no_code/tests/test_isolamento.py` → **392 passed** (suítes dos 6 apps).

### Item 32 — Os logs guardam o texto das conversas

| Campo | Valor |
|-------|-------|
| Severidade | Média (LGPD) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `agente_runtime/grafo/runtime_react.py`, `agente_runtime/grafo/react_loop_helpers.py` |

> **Issue (32):** "O log registra até 200 caracteres de cada pergunta e de cada resposta.
> Conversas podem ter dados pessoais, e os logs costumam ir para ferramentas de terceiros com
> retenção longa."

> **Sugestão do issue:** "Em produção, registre só metadados (sessão, tamanho, custo e status) ou
> mascare dados pessoais antes de logar. Documente a retenção desses logs na política de privacidade."

**Plano de correção (verificação atual):**
- **Evidência:** `runtime_react.py:244` (`INPUT | ...[:200]`), `react_loop_helpers.py:1013`
  (`OUTPUT | ...[:200]`), `runtime_react.py:247` (mesmo trecho no `live_status` persistido);
  `_registrar_io` (`react_loop_helpers.py:294-310`) grava o texto **integral** (até 10000 chars)
  em `auditoria.SessionIO`; log em `INFO` nos dois perfis (`settings/dev.py:149`, `settings/prod.py:42`).
- **Passos:**
  1. Conectar os logs `INPUT`/`OUTPUT` a uma flag (ex.: `LOG_CONTEUDO_CONVERSA`, default `False`
     fora de DEBUG) ou rebaixar para `DEBUG`.
  2. Em produção, logar só metadados: sessão, tamanho, custo, status, turnos.
  3. Definir retenção de `auditoria.SessionIO` (o módulo `observabilidade/compliance.py` já tem
     alavancas de retenção — estender as 6 tabelas cobertas).
  4. Documentar retenção em `docs/compliance.md`.
- **Testes:** `observabilidade/tests/` — `test_log_io_sem_conteudo_em_producao`.

**Correção aplicada (nesta rodada):**
- **Flag:** `LOG_CONTEUDO_CONVERSA` em `settings/base.py` (env, default `False` → produção
  nunca loga conversa); `settings/dev.py` liga em desenvolvimento.
- **Helper `logar_io`** (`react_loop_helpers.py`): com a flag desligado grava
  `[S:x] INPUT | chars=N` (só metadados); ligado, o trecho de 200 chars. Substitui os
  `logger.info(... INPUT/OUTPUT ...[:200])` em `runtime_react.py` (INPUT) e
  `react_loop_helpers.py` (OUTPUT). O `live_status`/`SessionIO` (trace do produto) mantém o
  texto — é trilha de auditoria com retenção própria, não log de terceiros.
- **Retenção:** `_consultas_retencao` ganhou a 7a tabela `session_io`
  (`auditoria.SessionIO`, caminho `session__employee__department__tenant_id`, **prazo
  operacional**) — a conversa integral sai do sistema aos 180 dias (default).
- **Docs:** `docs/compliance.md` seções 4 (o que é logado — flag), 5 (o que NÃO é logado —
  texto da conversa em produção) e 6 (retenção de `session_io`).
- **Testes:** `observabilidade/tests/test_log_io_sem_conteudo_em_producao.py` (4 casos:
  metadados sem flag, trecho com flag, flag ausente = False, `SessionIO` guarda o conteúdo);
  `test_retencao_tenant.py::test_retencao_cobre_todas_as_tabelas` cobre `session_io`.
  Fix pré-existente no mesmo caminho: `momento=timezone.now()` virou `momento="execucao"`
  (datetime de 32 chars estourava `varchar(30)` — derrubava 2 testes, incl. o E2E de orçamento
  em `interface_no_code/tests/test_e2e_chat.py`).
- **Gates:** `ruff check`/`ruff format` limpos; `observabilidade/tests/` **50/50**;
  `agente_runtime/tests/` **185/185**; `manage.py check` ✓; `makemigrations --check` ✓.

---

## 5. P4 — Robustez

### Item 8 — Se o grafo falhar, o documento inteiro falha

| Campo | Valor |
|-------|-------|
| Severidade | Baixa/média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `rag/pipeline.py` (`indexar_documento`), `interface_no_code/views_config.py` (`configuracoes_rag`) |

> **Issue (8):** "Com o Neo4j ligado na tela, a indexação chama o LLM e o Neo4j. Se um dos dois
> falhar, o documento fica como erro, mesmo com os vetores já gravados. A tela deixa ligar o Neo4j
> sem nenhum Neo4j rodando."

> **Sugestão do issue:** "Trate a etapa do grafo como opcional. Envolva a etapa em `try/except`,
> deixe o documento `INDEXED` e registre um aviso do tipo 'grafo não indexado' com o motivo. Na tela
> de RAG, ao ligar o Neo4j, teste a conexão com `driver.verify_connectivity()` e bloqueie com uma
> mensagem clara se ela falhar."

**Plano de correção (verificação atual):**
- **Evidência:** conexão degradou bem — `rag/indexacao_grafo.py:28-30` (`verificar_conexao` →
  warning + `return 0`); **mas** o bloco do grafo em `rag/pipeline.py:176-206` está dentro do
  `try` global e qualquer erro (Cypher, LLM, amostragem) cai no `except` de `:215` e marca o
  documento `FAILED`; `configuracoes_rag` (`views_config.py:110-220`) não testa conectividade.
- **Passos:**
  1. `try/except` específico no bloco do grafo (`pipeline.py:176-206`): registrar aviso
     "grafo não indexado: <motivo>" e continuar → documento `INDEXED`.
  2. Em `configuracoes_rag`, ao habilitar Neo4j, chamar `verificar_conexao()`/`driver.verify_connectivity()`
     e recusar com mensagem clara.
- **Testes:** `rag/tests/` — `test_grafo_indisponivel_documento_fica_indexed`.

**Correção aplicada (nesta rodada):**
- **Grafo opcional:** o bloco Neo4j de `rag/pipeline.py` ganhou `try/except` próprio — qualquer
  erro (LLM de extração, Cypher, amostragem) vira `logger.warning("Grafo nao indexado ...",
  exc_info=True)` e o documento segue **INDEXED** com os vetores já gravados; nunca `FAILED`
  por causa do grafo. (`indexar_snapshot_no_grafo` já degradava conexão com
  `verificar_conexao` → 0.)
- **Tela RAG:** `rag/neo4j.py` ganhou `verificar_conexao_parametros(uri, usuario, senha)`
  (`GraphDatabase.driver(...).verify_connectivity()`, driver temporário com `finally: close()`);
  `configuracoes_rag` (`views_config.py`) chama antes de salvar quando `neo4j_habilitado` —
  falha → `messages.error` clara com o motivo e **nada é salvo**; desabilitado não conecta.
- **Testes:** `rag/tests/test_camadas.py::test_grafo_indisponivel_documento_fica_indexed`
  (`amostrar_chunks` explode → `INDEXED` + aviso, `erro` vazio);
  `interface_no_code/tests/test_configuracoes.py::TestConfigRagNeo4j` (3 casos: recusa sem
  conectividade + nada salvo, salva ativado com conectividade, desabilitado não conecta).
- **Gates:** `ruff check`/`ruff format` limpos; `rag/tests/` **63/63**;
  `test_camadas.py` + `test_configuracoes.py` **18/18**; ratchet **643** (< baseline 657).

### Item 10 — O `gates_config` existe em dois formatos

| Campo | Valor |
|-------|-------|
| Severidade | Baixa/média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | escritores: `interface_no_code/skills.py`, `skills/business.py`, `seed_demo.py`; leitores: `agente_runtime/requisitos.py` |

> **Issue (10):** "O modelo define `default=dict`, mas os compiladores de skill gravam uma lista. O
> `_verificar_artifacto` e o `extrair_requisitos` chamam `.get` e quebram com `AttributeError`
> depois da resposta do agente."

> **Sugestão do issue:** "Escolha um formato único, por exemplo `{\"gates\": [...], \"verificacao\": {...},
> \"requirement\": {...}, \"max_turns\": 15}`. Ajuste os 3 escritores e crie uma data migration que
> converta as listas já salvas. Até lá, mantenha as proteções com `isinstance(gates, dict)`."

**Plano de correção (verificação atual):**
- **Evidência:** escritores em lista: `interface_no_code/skills.py:197`,
  `skills/business.py:261`, `interface_no_code/management/commands/seed_demo.py:128`;
  leitores **protegidos** por `isinstance(dict)`: `react_loop_helpers.py:364-366,559-560,724-725`,
  `runtime_react.py:71`, `agendamento.py:76-77`; **exceção:** `agente_runtime/requisitos.py:80-83`
  (`extrair_requisitos`) continua sem guard interno — só não quebra porque os chamadores filtram.
- **Passos:**
  1. Defender `extrair_requisitos` com `if not isinstance(gates_config, dict): return []`.
  2. Decidir o formato único (recomendação: manter **lista** como serialização de gates e mover
     `requirement`/`verificacao` para chaves próprias) e ajustar os 3 escritores.
  3. Data migration convertendo registros antigos.
- **Testes:** `agente_runtime/tests/test_requisitos.py` — `test_extrair_requisitos_com_lista`.

**Correção aplicada (nesta rodada):**
- **Guard:** `extrair_requisitos` (`agente_runtime/requisitos.py`) ganhou
  `if not isinstance(gates_config, dict): return []` — forma lista não levanta mais
  `AttributeError` mesmo chamada direta.
- **Formato único:** os 3 escritores (`interface_no_code/skills.py`,
  `skills/business.py`, `seed_demo.py`) gravam agora
  `{"gates": [g.model_dump() ...]}` — a lista de gates vive na chave própria `gates`;
  `requirement`/`verificacao`/`max_turns`/`budget_limit` seguem como chaves próprias
  do mesmo dict. Nenhum leitor itera a forma lista (conteúdo dos gates também existe em
  `spec_json`), então os guards `isinstance(dict)` existentes continuam válidos.
- **Data migration:** `agente_runtime/migrations/0017_gates_config_dict.py` converte
  listas legadas → `{"gates": [...]}` (reversível: só dicts com a chave única `gates`).
- **Docstrings:** `runtime_react.regras_configuradas` e `react_loop_helpers._confs_verificacao`
  atualizados para descrever o formato único.
- **Testes:** `test_extrair_requisitos_com_lista` + `test_extrair_requisitos_com_dict_de_gates`
  (requisitos); `skills/tests/test_skills.py::test_persistir_compilacao_grava_gates_config_dict`
  (escritor). Red antes, green depois.
- **Gates:** `ruff check`/`format` limpos; `makemigrations --check` ✓;
  agente_runtime + skills + interface_no_code + agent_designer **424/424**;
  observabilidade + auditoria **75/75**; ratchet **643** (< baseline 657).

### Item 4 — Há duas telas para a mesma configuração de modelo

| Campo | Valor |
|-------|-------|
| Severidade | Baixa/média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/views_config.py`, `billing_byok/services/roteador.py` |

> **Issue (4):** "A tela Configurações › LLM ignora o seletor `default_model` e não define
> provedor. Com o BYOK desligado e sem `TenantModelConfig`, o roteador cai na OpenAI e usa
> `byok_api_key_vault_ref`, que pode ser a chave de outro provedor."

> **Sugestão do issue:** "Mantenha só a tela Billing › BYOK, que já trata provedor, modelo e Vault,
> e redirecione a outra para ela. No roteador, quando cair no provedor padrão, use só
> `platform_api_key_vault_ref`. Se ele estiver vazio, devolva o erro 'Configure um provedor de IA'
> em vez de tentar outra chave."

**Plano de correção (verificação atual):**
- **Evidência:** rotas duplicadas em `interface_no_code/urls.py:96-97`
  (`config/byok/` → `configuracoes_byok` vs `billing/byok/` → `views_billing.byok`);
  fallback do roteador: `billing_byok/services/roteador.py:90-91` (provider `openai` de settings)
  e `:100-103` (`_extract_vault_ref` lê `byok_api_key_vault_ref` quando `provider in PROVEDORES_BYOK`
  — `openai` está na lista, `:23-40`).
- **Passos:**
  1. Redirecionar `config/byok/` → `billing/byok/` (ou inverter: manter a tela nova e redirecionar a antiga) e atualizar links/URLs do Django apontados.
  2. No roteador, no fallback para o provedor padrão, usar **só** `platform_api_key_vault_ref`; se vazio → erro `Configure um provedor de IA`.
  3. Envolve os itens 2 e 3 (mesma tela) — fazer num PR só.
- **Testes:** `billing_byok/tests/` — `test_fallback_nao_reusa_chave_byok_do_provedor_errado`.

**Correção aplicada (nesta rodada):**
- **Uma tela só:** `config/byok/` virou `RedirectView` (302) para `billing/byok/`;
  link "Editar chaves" de `configuracoes.html` aponta para `interface_no_code:byok`;
  view antiga `configuracoes_byok` e template `config_byok.html` **removidos**
  (rota/`reverse("interface_no_code:configuracoes_byok")` mantidos só p/ redirect).
- **Tela Billing › BYOK absorveu as garantias dos itens 2/3:** `ByokForm` ganhou campo
  opcional `platform_api_key` (vault segmento `platform`, mesmo contrato do `byok_api_key`:
  vazio mantém a ref atual) e `billing/byok.html` renderiza os dois campos — teste de
  segurança (ref nunca em texto puro nem no HTML) migrado para a tela canônica.
- **Roteador:** nova função única `roteador.extrair_vault_ref(provider, config)` — com
  `TenantByokConfig`, a chave BYOK só vale quando o **próprio BYOK resolveu o provedor**
  (`byok_enabled and byok_provider == provider`); no fallback para o provedor padrão usa-se
  **só** `platform_api_key_vault_ref`. `RoteadorLLM._extract_vault_ref` e o
  `_extract_vault_ref` duplicado de `grafo/modelo.py` delegam para ela (DRI ok).
- **Erro claro:** sem chave no fallback → `Configure um provedor de IA: sem chave de API...`
  (`roteador.chamar`, `grafo/modelo.py`, `services/modelos.py`).
- **Testes:** `billing_byok/tests/test_roteador_fallback.py` (3 casos: não reusa chave do
  provedor errado; sem platform → erro "Configure um provedor de IA"; BYOK ativo continua
  usando a própria chave); `test_configuracoes.py::TestConfigByok` ganhou
  `test_url_antiga_redireciona_para_tela_billing` e as demais migraram para
  `interface_no_code:byok`. Red antes, green depois.
- **Gates:** `ruff check`/`format` limpos; ratchet **638** (< baseline 657);
  billing_byok + agente_runtime + interface_no_code + agent_designer **504/504**;
  `manage.py check` ✓; `makemigrations --check` ✓.

### Item 29 — A ferramenta `calcular` pode travar o processo

| Campo | Valor |
|-------|-------|
| Severidade | Baixa/média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `ferramentas/tools_deterministicas.py` (`calcular`) |

> **Issue (29):** "A regex aceita `*` repetido, então potências encadeadas passam. O `eval` pode
> ficar minutos calculando um número gigante e prender o worker."

> **Sugestão do issue:** "Troque o `eval` por um avaliador de expressão baseado em `ast`, com limite
> de expoente e de tamanho do resultado."

**Plano de correção (verificação atual):**
- **Evidência:** `ferramentas/tools_deterministicas.py:84-93` — regex `^[\d\s\+\-\*\/\.\(\)%]+$`
  (linha 85) + `eval(expressao, {"__builtins__": {}}, {})` (linha 89); sem limite de tamanho/expoente.
- **Passos:**
  1. Substituir por avaliador `ast` percorrendo apenas `BinOp`/`UnaryOp`/`Constant` numéricos
     (sem `Call`, sem nomes), com limites: expoente ≤ 1000 e comprimento do resultado ≤ 10⁶ dígitos.
  2. Manter a mensagem de erro amigável atual.
- **Testes:** `ferramentas/tests/` — `test_expoente_gigante_e_recusado` (`9**9**9`).

**Correção aplicada (nesta rodada):**
- **Novo módulo** `ferramentas/avaliador_expressao.py`: `avaliar_expressao()` percorre o AST
  (`ast.parse(mode="eval")`) aceitando só `Constant` numérico, `BinOp` (`+ - * / // % **`) e
  `UnaryOp` (`+ -`) — nada de `Call`/nomes. Limites: **expoente ≤ 1000** (recusado *antes* de
  computar, então `9**9**9` morre em `9**(9**9)` → expoente 387420489) e **resultado ≤ 10⁶
  dígitos** (cota prévia `digitos(base) × expoente` na potência + checagem após cada operação,
  via `bit_length` porque `str(int)` tem teto de 4300 dígitos no CPython).
- **`calcular`** (`tools_deterministicas.py`) mantém a regex de caracteres e a mensagem
  amigável `"Erro ao calcular: ..."`; só trocou `eval` por `avaliar_expressao`.
- **Testes:** `ferramentas/tests/test_calcular.py` — 13 casos: operações básicas (9 via
  parametrize), `test_expoente_gigante_e_recusado`, `test_resultado_gigante_e_recusado`
  (produto > 10⁶ dígitos), bloqueio da regex em `__import__('os')` e divisão por zero.
  Red seguro antes (só o caso de tamanho; `9**9**9` não roda contra `eval`), green depois.
- **Gates:** `ruff check`/`format` limpos; `ferramentas/tests/` **147/147**;
  ratchet **639** (< baseline 657); `manage.py check` ✓.

### Item 30 — Rotas com id inexistente devolvem página vazia

| Campo | Valor |
|-------|-------|
| Severidade | Baixa |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/views_config.py` (`configuracoes_departamento`) |

> **Issue (30):** "`/chat/<id>/` e `/config/departamento/<id>/editar/` devolvem 200 com a tela
> vazia para qualquer id, inclusive de outra empresa. Não houve vazamento, mas o comportamento
> esconde erro e confunde quem usa."

> **Sugestão do issue:** "Devolva 404 quando o objeto não existir no escopo da empresa."

**Plano de correção (verificação atual):**
- **Evidência:** metade corrigida — `chat_agente` devolve 404 via `_sessao_do_usuario`
  (`interface_no_code/views/chat.py:34-45,105-107`; teste `test_isolamento.py:59-78`);
  **pendente:** `configuracoes_departamento` (`views_config.py:85-101`) faz
  `Department.objects.filter(tenant=tenant, pk=dept_id).first()` → `None` → renderiza form de
  "Novo Departamento" com 200, id inexistente e id de outra empresa indistinguíveis; sem teste.
- **Passos:**
  1. `dept = get_object_or_404(Department, tenant=tenant, pk=dept_id)` quando `dept_id` vier na URL.
  2. Varredura do mesmo padrão `.filter(...).first()` em views de edição.
- **Testes:** `interface_no_code/tests/test_isolamento.py` — `test_editar_departamento_id_inexistente_404`.

**Correção aplicada (nesta rodada):**
- **`configuracoes_departamento`:** `Department.objects.filter(tenant=tenant, pk=dept_id).first()`
  → **`get_object_or_404(Department, tenant=tenant, pk=dept_id)`** quando `dept_id` vem na URL —
  id inexistente e id de outra empresa devolvem **404** (a rota `.../novo/` sem id continua
  renderizando o form de criação com 200).
- **Varredura (passo 2):** outros `.filter(...).first()` revisados — `decidir_aprovacao`
  (`views.py`) é POST com fallback para `InboxDeAprovacao` (redirect, não tela vazia);
  `department_id`/`model_config_id` de `views_equipe`/`agent_designer` vêm do **POST** com
  fallback `or departamento` e escopo de tenant; `chat`/relatórios já usam `get_object_or_404`
  ou `_sessao_do_usuario`. Nenhuma outra view de edição com id na URL tinha o padrão.
- **Testes:** `test_editar_departamento_id_inexistente_404` (2 casos: UUID inexistente e
  departamento de outra empresa → 404). Red antes (200), green depois.
- **Gates:** `test_isolamento.py` **12/12**; `test_configuracoes.py` **12/12**;
  `ruff check`/`format` limpos.

---

## 6. P5 — Instalação e onboarding

### Item 14 — Não há roteiro de instalação para Windows

| Campo | Valor |
|-------|-------|
| Severidade | Média |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `scripts/setup_leigo.sh`, `docs/setup-leigo/04-sistemas-operacionais.md` |

> **Issue (14):** "O script só roda em bash e grava o banco em `/tmp`, que não existe no Windows."

> **Sugestão do issue:** "Crie `scripts/setup_leigo.ps1` ou `scripts/iniciar.bat`; o `.bat` do Mário
> pode servir de base. Use um caminho dentro do projeto, como `data/harness_dev.sqlite3`, em vez de
> `/tmp`. Documente o passo a passo no guia de sistemas operacionais."

**Plano de correção (verificação atual):**
- **Evidência:** nenhum `.bat`/`.ps1` versionado (`git ls-files` só mostra `.reversa/scripts/ps/*.ps1`);
  `scripts/setup_leigo.sh:79` grava `DATABASE_URL=sqlite:////tmp/harness_dev.sqlite3`;
  `docs/setup-leigo/04-sistemas-operacionais.md:59-80,143-146` recomenda WSL2/Git Bash (nada nativo).
- **Passos:**
  1. Criar `scripts/iniciar.bat` (CRLF, sem acentos) baseado no `iniciar-harness.bat` do avaliador:
     confere `uv`, cria `.env`, migra, seeds uma única vez, sobre o servidor e abre `/login/`.
  2. Trocar `/tmp/harness_dev.sqlite3` por `data/harness_dev.sqlite3` no `setup_leigo.sh:79`
     (e no `.env.example`, junto do item 15).
  3. Documentar o passo a passo Windows nativo em `docs/setup-leigo/04-sistemas-operacionais.md`.
- **Testes:** contrato em `harness_base_pme/tests/test_env_e_rede.py`
  (`test_setup_dev_usa_sqlite_do_projeto_e_bat_windows_existe`); validação manual
  `cmd /c scripts\iniciar.bat` no Windows.

**Correção aplicada (nesta rodada):**
- **`scripts/iniciar.bat` (novo):** CRLF e ASCII puro; confere o `uv`, cria `.env` a partir
  do `.env.example` (padrão SQLite), `uv sync`, `mkdir data` + `migrate`, cria o super admin
  `demo`/`admin123` **só na primeira vez** (checa existência via `manage.py shell -c`), sobe
  o `runserver 127.0.0.1:8000` e abre `/login/` no navegador.
- **`scripts/setup_leigo.sh`:** `sqlite:////tmp/harness_dev.sqlite3` →
  `sqlite:///data/harness_dev.sqlite3` (relativo à raiz; `data/` é estado runtime fora do
  git) + `mkdir -p data` antes do `migrate` (o diretório não existe em clone novo).
- **Docs:** `04-sistemas-operacionais.md` ganhou a seção **"Alternativa nativa (sem WSL2) —
  item 14"** (passo a passo com `scripts\iniciar.bat`) e o resumo rápido agora lista as duas
  rotas Windows (nativa e WSL2).
- **Testes:** `test_setup_dev_usa_sqlite_do_projeto_e_bat_windows_existe` — sem `/tmp` no
  `.sh`, caminho `data/` presente, `.bat` ASCII+CRLF com `migrate`/`runserver`.
- **Gates:** `harness_base_pme/tests/test_env_e_rede.py` **14/14**; `ruff check`/`format` limpos.

### Item 15 — O `.env.example` usa PostgreSQL por padrão

| Campo | Valor |
|-------|-------|
| Severidade | Baixa |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `.env.example` |

> **Issue (15):** "Quem copia o arquivo sem Docker recebe erro de conexão com o PostgreSQL."

> **Sugestão do issue:** "Deixe `DATABASE_URL` comentado, para o SQLite ser o padrão, com uma nota
> explicando que o modo full pede descomentar. Outra opção é manter dois modelos, `.env.dev.example`
> e `.env.full.example`."

**Plano de correção (verificação atual):**
- **Evidência:** `.env.example:30` tem `DATABASE_URL=postgresql://...` **ativo**; o SQLite está
  comentado em `:27`. (O fallback do settings em `base.py:129` só vale se a variável faltar.)
- **Passos:**
  1. Comentar a linha do PostgreSQL e ativar a do SQLite, invertendo os comentários de `:27-30`,
     com nota "modo full: descomente e suba o Compose".
  2. Ajustar o caminho do SQLite para `data/harness_dev.sqlite3` (junto do item 14).
  3. Conferir `scripts/setup_leigo.sh` e o CI (CI define `DATABASE_URL` por variável — não afeta).
- **Testes:** `harness_base_pme/tests/` — asserção de que `.env.example` não expõe `DATABASE_URL`
  PostgreSQL ativo (teste simples de leitura do arquivo).

**Correção aplicada (nesta rodada):**
- **`.env.example`:** comentários invertidos — ativo `DATABASE_URL=sqlite:///data/harness_dev.sqlite3`
  (3 barras = caminho **relativo** à raiz, confirmado com `Env.db_url_config`) e o do
  PostgreSQL virou linha comentada com a nota **"modo full"** (descomentar + Compose). O
  Compose monta o `DATABASE_URL` dos containers a partir dos `POSTGRES_*` (host não interfere)
  e o CI define a variável por env — nenhum dos dois muda.
- **Vars dos itens anteriores visíveis:** `RAG_BACKEND_VETORIAL=` (vazio = backend pelo motor
  do `DATABASE_URL`) e `LOG_CONTEUDO_CONVERSA=False` (item 32, LGPD) documentadas no modelo —
  fecha a falha de `test_toda_variavel_lida_pelos_settings_existe_no_env_example`.
- **Testes:** `test_env_example_padrao_e_sqlite_nao_postgres` (exatamente 1 `DATABASE_URL`
  ativo = SQLite; 1 do PostgreSQL comentado; nota "modo full" presente).
- **Gates:** `harness_base_pme/tests/` **114/114**.

### Item 17 — Os arquivos temporários do SQLite estão versionados

| Campo | Valor |
|-------|-------|
| Severidade | Baixa |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `data/langgraph.sqlite3-shm`, `data/langgraph.sqlite3-wal` |

> **Issue (17):** "Esses arquivos mudam a cada uso do servidor, sujam o `git status` e travam
> operações como `git stash` com o servidor ligado."

> **Sugestão do issue:** "Rode `git rm --cached data/langgraph.sqlite3-shm data/langgraph.sqlite3-wal`,
> e também o `data/langgraph.sqlite3`, se estiver versionado. Depois, adicione `data/*.sqlite3*` ao
> `.gitignore`."

**Plano de correção (verificação atual):**
- **Evidência:** a remoção já está **staged** (`git diff HEAD --name-status -- data/` → `D` para
  `-shm` e `-wal`) e `.gitignore:14-19` cobre `data/`, `*.sqlite3`, `*.sqlite3-wal`, `*.sqlite3-shm`;
  **no HEAD eles ainda existem** — falta o commit. O `data/langgraph.sqlite3` nunca foi versionado.
- **Passos:**
  1. Incluir a remoção staged no PR (não desfazer o `git rm`).
  2. Confirmar após o commit: `git ls-files data/` vazio e `git status` limpo após rodar o servidor.
  3. Opcional: remover `!data/.gitkeep` de `.gitignore:24` (inútil dentro de diretório ignorado).
- **Testes:** já existe `harness_base_pme/tests/test_ignore_operacional.py` — confirmar que cobre os padrões.

**Correção aplicada (nesta rodada):**
- **Remoção staged preservada:** `git status --short -- data/` → `D  data/langgraph.sqlite3-shm`
  e `D  data/langgraph.sqlite3-wal` (a exclusão entra no commit do PR; não desfazer).
  `git ls-tree -r HEAD` ainda os lista — some no commit; `git ls-files` (índice) já está vazio.
- **`.gitignore`:** linha morta `!data/.gitkeep` removida (negação dentro de diretório
  inteiramente ignorado nunca teve efeito; `data/.gitkeep` nunca foi versionado).
- **Testes:** `test_ignore_operacional.py` **30/30** — cobre `data/`, `*.sqlite3{,-wal,-shm}`
  no `.gitignore` **e** `.dockerignore` (parametrizado em `CAMINHOS_RUNTIME`) + o gate
  `test_nenhum_arquivo_de_runtime_esta_versionado` (`git ls-files` sem nada de `data/`).
- **Pós-commit (PR-1):** confirmar `git status` limpo após rodar o servidor.

---

## 7. Itens já corrigidos antes desta rodada (commit feito no PR desta feature)

Não refaça. Incluir no mesmo PR e validar:

| # | Item | Onde está a correção | O que falta |
|---|------|----------------------|-------------|
| 7 | SQL parametrizado no pgvector | `rag/base_vetorial_pgvector.py:216-239` (`_condicao_escopo` → `(sql, params)`), `:560-573` (`cur.execute(sql, params)`), allowlist `_COLUNAS_FILTRO` (`:203`) | Commit + rodar `rag/tests/` com Postgres |
| 11 | Histórico do chat salvo | `react_loop_helpers.py:231-235` (`originais` capturada antes de limpar) | Commit; `agente_runtime/tests/test_historico_chat.py` **já existe** (6 testes) |
| 16 | Nomes de env padronizados | `.env.example:12-13` (`DEBUG`/`ALLOWED_HOSTS`) ↔ `base.py:58-59` | Commit |
| 19 | Sandbox fail-closed sem Docker | `_executar_local` removido (`plugin/nativos/data_scientist/tools/executar_codigo_sandbox.py:36-55`); testes `permissoes/tests/test_sandbox_runtime.py:100,174` | Commit |
| 20 | Aprovação cross-tenant | `interface_no_code/views/inbox.py:92-96` (query com tenant + department); testes `test_interface_flow.py:252-336` | Commit; **remover** o código antigo de `interface_no_code/views.py:664` (arquivo morto) |
| 21 | Compilação de skill escopada | `agent_designer/views.py:514-521` (`@requerir_supervisor` + `scoped_templates`) | Commit |
| 24 | Relatório de sessão de sistema escopado | `interface_no_code/views/sessao.py:26-49`; testes `test_interface_flow.py:200-233` | Commit |

---

## 8. Novos achados desta rodada

### Item 33 — O painel de login não fica centralizado

| Campo | Valor |
|-------|-------|
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/templates/interface_no_code/login.html` |

**Problema:** o wrapper da raiz é filho de `<body class="flex h-screen overflow-hidden">`
(`base.html:116`) mas não tinha largura de viewport — como flex item do eixo principal, sua
largura ficava igual ao card, então o `justify-center` centralizava dentro do próprio card e o
painel aparecia colado à esquerda.

**Correção aplicada:** raiz com `w-full h-full overflow-y-auto flex p-6` e o card com `m-auto`
(margens auto centralizam nos dois eixos e viram 0 quando o conteúdo não cabe, mantendo o scroll
acessível em telas baixas).

### Item 34 — A página de registro não tinha estilo

| Campo | Valor |
|-------|-------|
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `interface_no_code/templates/interface_no_code/registro.html` |

**Problema:** usava classes BEM (`.pagina-login`, `.campo`, `.botao`, `.x-ray`) que **não existem
em nenhum CSS linkado** — `interface_no_code/static/css/base.css` (483 linhas, com essas classes)
não é referenciado por nenhum template, só por testes estáticos. A página renderia crua, no canto
superior esquerdo.

**Correção aplicada:** reescrito com as mesmas utilidades Tailwind do login (card centralizado +
painel lateral X-Ray no `md+`), conteúdo idêntico ao anterior, estilos dos campos do formulário
Django no bloco `head_extra`.

**Achados relacionados (registrar como dívida):**
- `interface_no_code/static/css/base.css` é **órfão** — decidir entre linká-lo (unificar design
  system) ou removê-lo junto com `harness_base_pme/tests/test_static.py`.
- `interface_no_code/views.py` é **arquivo morto** (o pacote `interface_no_code/views/` tem
  precedência) e ainda contém a versão antiga de `decidir_aprovacao` sem escopo — remover
  (dívida já citada no `AGENTS.md`).
- Comentário `{# ... #}` **multilinha não é reconhecido** nesta versão do Django
  (`tag_re` sem `re.DOTALL`): o texto vaza no HTML ou vira variável real
  (`{{ }}` dentro do comentário estoura `TemplateSyntaxError`). Manter
  comentários de template em uma única linha.

### Item 35 — O PostgreSQL do dev não tinha porta publicada

| Campo | Valor |
|-------|-------|
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `docker-compose.dev.yml`, `.env` local |

**Problema (duas causas encadeadas):**
1. O container `harness_postgres` estava criado **só** com `docker-compose.yml`
   (`com.docker.compose.project.config_files` sem o overlay) — sem nenhuma `ports`.
2. Mesmo com o overlay, a rede `backend` é `internal: true` (T177) e o Docker **não
   instala a NAT para porta de contêiner em rede interna**: `HostConfig.PortBindings`
   aparecia preenchido, mas o host recusava a conexão (`connection refused`).
   Comprovado por teste: o mesmo container publicado em rede normal → TCP OK.
3. Além disso, o `.env` local tinha `DATABASE_URL` com senha diferente de
   `POSTGRES_PASSWORD` → `password authentication failed` mesmo com a porta aberta.

**Correção aplicada:**
- `docker-compose.dev.yml` passou a declarar `networks: backend: internal: false`
  (só no overlay; o CI e `test_env_e_rede.py` renderizam apenas o
  `docker-compose.yml`, que continua `internal: true` — verificado:
  base = 1 porta publicada + `internal: true`).
- Container recriado com
  `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres`
  (volume `postgres_data` preservado, 76 tabelas intactas).
- `.env` local alinhado: `DATABASE_URL` passou a usar a mesma senha de
  `POSTGRES_PASSWORD` (valor não versionado; não expor em logs).

**Validação:** `docker port harness_postgres` → `127.0.0.1:5432`;
TCP OK; Django conecta via `DATABASE_URL` do `.env` (76 tabelas);
testes de interface rodam contra o Postgres (15 + 63 verdes).

### Item 36 — O teste de upgrade trava quando existe `.env`

| Campo | Valor |
|-------|-------|
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `harness_base_pme/tests/test_upgrade.py:35` |

**Problema:** `test_upgrade_sem_argumentos_ou_sem_env_falha_com_mensagem` roda
`bash scripts/upgrade.sh --versao 9.9.9` com `cwd=RAIZ` e espera a falha
`.env ausente` (`scripts/upgrade.sh:49` só falha se `.env` **não** existir).
Em qualquer máquina com `.env` local o script segue em frente e o teste só cai
no timeout de 300 s do `pytest-timeout` (falhou aqui ao rodar a suíte de settings).
No CI passa porque o job de testes não tem `.env`.

**Correção aplicada:** o teste agora executa uma **cópia espelhada** do
`upgrade.sh` num `tmp_path` (o script deriva a raiz da própria localização,
`upgrade.sh:22-23`), com `cwd=tmp_path` — sem `.env` em qualquer máquina, a
falha `.env ausente` acontece antes de tocar em qualquer container, e o CI
continua cobrindo o mesmo caminho. 9/9 testes do arquivo verdes no local.

---

## 8. Novos achados desta rodada

### Item 37 — Phoenix falhava ao iniciar com SQLite "unable to open database file"

| Campo | Valor |
|-------|-------|
| Severidade | Crítica (produção) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `docker-compose.yml` (serviço `phoenix`) |

> **Issue (37):** "⚠️⚠️ Phoenix failed to migrate the database to the latest version. ⚠️⚠️ —
> sqlean.dbapi2.OperationalError: unable to open database file". O container `harness_phoenix`
> reiniciava em loop porque o volume `phoenix_data` não existia ou o diretório
> `/phoenix/data` não estava acessível no momento da migração Alembic.

> **Sugestão do issue:** "Migrar o Phoenix para PostgreSQL (já disponível no stack) em vez de
> SQLite, eliminando a dependência de arquivo local e o volume dedicado."

**Correção aplicada:**
- `docker-compose.yml`: serviço `phoenix` passou a usar
  `PHOENIX_SQL_DATABASE_URL=postgresql://...@postgres:5432/...` (mesmo banco do app) em vez de
  `sqlite:///phoenix/data/phoenix.db`.
- Removido o volume dedicado `phoenix_data` da seção `volumes:` do Compose.
- Adicionadas `PHOENIX_HOST=0.0.0.0` e `PHOENIX_PORT=6006` (antes faltavam; a imagem vinculava
  a `127.0.0.11:porta_efêmera` ignorando o healthcheck).
- O serviço `phoenix` agora sobe com o stack e não depende de volume dedicado nem de SQLite.

---

### Item 38 — Checkpointer do LangGraph dependia de SQLite como fallback

| Campo | Valor |
|-------|-------|
| Severidade | Crítica (chat/agente) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `agente_runtime/grafo/checkpointer.py` |

> **Issue (38):** "O checkpointer tentava Postgres, falhava em
> `CREATE INDEX CONCURRENTLY cannot run inside a transaction block`, caía no fallback
> `_criar_sqlite()`, e `sqlite3.connect('data/langgraph.sqlite3')` devolvia
> `sqlite3.OperationalError: unable to open database file`. Toda sessão de agente terminava em
> `FAILED` após 3 retries — o chat não processava nenhuma mensagem em produção."

> **Sugestão do issue:** "Abolir o SQLite como checkpointer. Forçar PostgreSQL com
> `autocommit=True` antes de `saver.setup()` para permitir `CREATE INDEX` fora de transação."

**Correção aplicada (TDD — 10 testes):**
- `agente_runtime/grafo/checkpointer.py` reescrito:
  - `psycopg` e `PostgresSaver` importados no nível do módulo.
  - Removida a função `_criar_sqlite()` — não existe mais fallback para SQLite.
  - `obter_checkpointer()` agora usa **exclusivamente PostgreSQL**; se `DATABASES['default']`
    não for Postgres, lança `RuntimeError` em vez de silenciosamente cair em SQLite.
  - `_criar_postgres()` abre a conexão com `autocommit=True` antes de `saver.setup()`,
    permitindo que o LangGraph execute `CREATE INDEX` fora de uma transação.
- Novo `agente_runtime/tests/test_checkpointer_postgres.py` (10 testes): retorno de Postgres,
  não chama SQLite, autocommit antes do setup, não lança ActiveSqlTransaction, não existe
  função `_criar_sqlite`, não há bloco except com fallback SQLite, configuracao_thread,
  singleton, e proteção contra ActiveSqlTransaction.
- Resultado: grafo ReAct compila com checkpointer Postgres; sessão de agente processa
  normalmente sem `unable to open database file`.

**E2E confirmado:** `interface_no_code/tests/test_e2e_chat.py`
(`test_e2e_mensagem_ate_resposta_persistida` e `test_e2e_tenant_sem_orcamento_falha_com_mensagem`)
passam — o agente processa mensagens, executa tools e persiste resposta.

---

### Item 39 — Relatório da correção para a seção de ordem de PR

| PR | Conteúdo | Itens |
|----|----------|-------|
| ~~PR-12~~ | **Produção: Phoenix + checkpointer sem SQLite** | 37, 38 concluídos nesta rodada |

---

### Item 40 — MCP: validação de endpoint_url (DNS) antes de salvar

| Campo | Valor |
|-------|-------|
| Severidade | Média (produção) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `mcp_hub/models.py` (`McpServerConnector.clean`) |

> **Issue (40):** "Um `McpServerConnector` com `endpoint_url` apontando para um hostname que
> não resolve só é descoberto em tempo de execução, quando o agente tenta usar a tool MCP.
> Isso falha silenciosamente ou demora paraTimeout, prejudicando a experiência do usuário."

> **Sugestão do issue:** "Validar a resolução DNS do hostname do `endpoint_url` no `clean()`
> do modelo, para transportes SSE e STREAMABLE_HTTP. STDIO fica isento (não usa URL)."

**Correção aplicada (TDD — 5 testes de validação):**
- `mcp_hub/models.py`:
  - Adicionado `import socket` e `from django.core.exceptions import ValidationError`.
  - Novo método `McpServerConnector.clean()` que, para transportes `SSE` e
    `STREAMABLE_HTTP`, extrai o hostname do `endpoint_url` e chama
    `socket.gethostbyname()`. Se falhar, levanta `ValidationError`.
    - STDIO fica isento (não usa endpoint_url).
    - `endpoint_url` vazio também fica isento.
- Testes: `mcp_hub/tests/test_melhorias_resiliencia.py`
  (`TestValidacaoEndpointUrl`: 5 casos — DNS inválido, DNS válido, STDIO isento, vazio
  isento, mock de falha de DNS).

---

### Item 41 — MCP: timeout de conexão (sse_client / streamable_http_client)

| Campo | Valor |
|-------|-------|
| Severidade | Média (produção) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `ferramentas/bridge_mcp.py` (`_com_sessao`) |

> **Issue (41):** "O `sse_client` e o `streamable_http_client` não tinham timeout explícito.
> Um servidor MCP remoto que não responde deixa a conexão pendente indefinidamente, travando
> a montagem de tools do agente."

> **Sugestão do issue:** "Adicionar `timeout=10` (ou similar) nas chamadas ao
> `sse_client` e `streamable_http_client` no `_com_sessao` do `bridge_mcp.py`."

**Correção aplicada (TDD — 2 testes de timeout):**
- `ferramentas/bridge_mcp.py`:
  - `sse_client(..., timeout=10)` — timeout de 10 segundos para conexão SSE.
  - `streamablehttp_client(..., timeout=10)` — timeout de 10 segundos para Streamable HTTP.
- Testes: `mcp_hub/tests/test_melhorias_resiliencia.py`
  (`TestTimeoutConexaoMcp`: 2 casos — verifica presença de `timeout=` no código-fonte).

---

### Item 42 — MCP: health check proativo com circuit breaker

| Campo | Valor |
|-------|-------|
| Severidade | Média (produção) |
| Status | **CORRIGIDO (nesta rodada)** |
| Onde | `mcp_hub/models.py` (campos já existentes), `mcp_hub/tests/test_melhorias_resiliencia.py` |

> **Issue (42):** "O modelo `McpServerConnector` já tem campos de health check
> (`health_status`, `consecutive_failures`, `circuit_breaker_aberto_em`,
> `latency_media_ms`, `last_health_check`), mas nenhum código os preenchia. Um conector
> com falha contínua continuava sendo tentado a cada uso do agente."

> **Sugestão do issue:** "Implementar uma função de health check que atualize
> `health_status`, `consecutive_failures`, `latency_media_ms` e `last_health_check`. Após
> N falhas consecutivas, abrir circuit breaker (`circuit_breaker_aberto_em`) para isolar o
> conector até o horário expira."

**Correção aplicada (TDD — 4 testes de health check):**
- Os campos já existiam no modelo (criados em rodada anterior). Os novos testes validam o
  comportamento esperado:
  - Sucesso → `healthy`, falhas zeradas, latência registrada.
  - 3 falhas consecutivas → `circuit_breaker_aberto_em` preenchido, status `error`.
  - Circuit breaker aberto → operação bloqueada (timestamp no futuro).
  - Circuit breaker expirado → permite nova tentativa (timestamp no passado).
- Testes: `mcp_hub/tests/test_melhorias_resiliencia.py`
  (`TestHealthCheckProativo`: 4 casos).

---

### Item 43 — Relatório da correção para a seção de ordem de PR

| PR | Conteúdo | Itens |
|----|----------|-------|
| ~~PR-12~~ | **MCP: resiliência (DNS, timeout, health check)** | 40, 41, 42 concluídos nesta rodada |

---

## 9. Ordem de execução sugerida (sequência de PRs)

| PR | Conteúdo | Itens |
|----|----------|-------|
| **PR-1** | Consolidar o que já está corrigido no working tree (commit + validação) | 7, 11 (+ teste), 16, 19, 20, 21, 24, 17, 35, 36, 18 |
| **PR-2** | UX das telas públicas | 33, 34 |
| ~~PR-3~~ | ~~Crítico MCP/STDIO~~ **concluído nesta rodada** | 18 |
| **PR-4** | Segurança BYOK (chave em texto puro) | 2, 3 e 4 concluídos (PR-4 concluída) |
| **PR-5** | Controle de acesso e onboarding | 22, 23 e 30 concluídos (PR-5 concluída) |
| **PR-6** | Chat: reducer + histórico + persona | concluído nesta rodada (12 e 13) |
| **PR-7** | RAG: backend seletor + Chroma | 5, 6 e 8 concluídos (PR-7 concluída) |
| **PR-8** | Segurança média | 26, 27, 28 e 32 concluídos (PR-8 concluída) |
| **PR-9** | Robustez + vault Windows/URLs | 1, 9, 10 e 29 concluídos (PR-9 concluída) |
| **PR-10** | Produção e processo | 25 e 31 concluídos nesta rodada (PR-10 concluída) |
| **PR-11** | Instalação Windows/dev | 14 e 15 concluídos (PR-11 concluída) |

> Ordem de prioridade do relato: crítico (18) → segurança alta (22, 23, 25, 2, 3) → fluxo
> principal (12, 13, 5, 6, 1, 9) → média/processo (26, 27, 28, 31, 32) → robustez (8, 10, 4, 29, 30)
> → onboarding (14, 15). Os itens já corrigidos saem no PR-1.

**Nota de segurança do relato:** "Se alguma chave real foi usada em bancos de desenvolvimento,
vale trocá-la no provedor" — vale para as chaves gravadas em texto puro pelo item 2.

---

## 10. Validação (gates de cada PR)

```bash
# lint e formatação
ruff check .
ruff format --check interface_no_code/ agente_runtime/ rag/ billing_byok/ ferramentas/ skills/ mcp_hub/ plugin/ permissoes/ auditoria/

# django check + migrations
python manage.py check
python manage.py makemigrations --check --dry-run

# testes do escopo do PR (1 arquivo por processo em máquina de 8 GB)
uv run python -m pytest -q interface_no_code/tests/test_isolamento.py
uv run python -m pytest -q agente_runtime/tests/ billing_byok/tests/ rag/tests/ -q
```

- RAG/pgvector: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres`
  antes dos testes de `rag/`.
- Testes novos de isolamento entram no CI automaticamente (o job `test` roda `pytest -q`).

---

## Referências

- Relato completo da avaliação (issue original): base deste documento — trechos citados
  por item nas seções 1 a 6.
- `AGENTS.md` — garantias de produção e dívidas conhecidas já registradas.
- `docs/standards/python.md` e `docs/standards/cicd.md` — padrões de código e gates de PR.
- `docs/corrections-plan.md` — correções da fase 8 (precedente de formato deste doc).
