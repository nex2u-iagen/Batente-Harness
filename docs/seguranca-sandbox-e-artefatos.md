# Avaliação de segurança: sandbox de arquivos, artefatos de sessão e opção A

**Data:** 2026-11-24  
**Escopo:** correção do `PermissionError` na sandbox de arquivos, exposição segura de artefatos gerados por ferramentas, e endurecimento do deploy (opção A).  
**Status:** implementado no working tree; testes de avaliação automatizados adicionados e executados.

## 1. Contexto e incidente

Durante o uso do chat, a tool `gerar_excel` falhou com:

```text
[Errno 13] Permission denied: '/app/data/sandbox/b5fa3a74-248a-4f17-a843-2f110d7badfb'
```

A causa raiz foi operacional: o processo da aplicação roda como usuário não-root `harness` (uid 999), enquanto o bind mount `./data:/app/data:Z` herdou dono/permissões do host incompatíveis com escrita pelo uid 999. A tool falhou de forma fechada (retornou erro; não escreveu fora do escopo). O incidente expôs dois pontos: (1) permissão de escrita na sandbox e (2) ausência de um fluxo de entrega do arquivo gerado ao usuário humano.

## 2. Objetivos de segurança

1. **Manter o app non-root** em runtime.
2. **Corrigir permissão de escrita** apenas onde necessário, com privilégio mínimo e efeito auditável/reproduzível no deploy.
3. **Confinar caminhos de arquivo** à sandbox do tenant/departamento, bloqueando traversal, symlink escape e absolutos fora da raiz.
4. **Expor artefatos gerados** ao humano e a agentes do mesmo escopo, sem criar canal de leitura arbitrária do filesystem.
5. **Não promover execução para host/OS** por decisão implícita do LLM; execução de código continua sob modelo de sandbox/gates.

## 3. Arquitetura adotada

### 3.1 Opção A — init-data one-shot (aprovada)

Foi adotada a **Opção A**: serviço `init-data` no `docker-compose.yml`.

| Propriedade | Valor | Motivo |
|---|---|---|
| Imagem | mesma do app (`harness-base-pme:${HARNESS_VERSION:-latest}`) | evita drift de versão |
| Usuário | `user: "0:0"` | privilégio só no container efêmero de init |
| Restart | `"no"` | one-shot, idempotente |
| Comando | `mkdir -p /app/data/sandbox /app/data/locks && chown -R harness:harness /app/data/sandbox /app/data/locks` | escopo mínimo: só dirs graváveis |
| Volume | `./data:/app/data:Z` | mesmo bind mount do app |
| Dependentes | `migrate`, `app`, `celery`, `celery-beat` com `service_completed_successfully` | tráfego só após permissão correta |
| Rede/portas | sem `ports`, sem rede extra necessária | sem superfície exposta |

**Por que assim:** corrige o dono do volume no ponto de montagem, antes do app subir, sem conceder root permanente ao processo da aplicação. O `chown` é limitado a `sandbox` e `locks`; não toca `/app`, código, banco, ou o volume inteiro recursivamente sem necessidade.

**Alternativas descartadas:** rodar app como root (amplia impacto de RCE); `chmod 777` (quebra confidencialidade/integridade entre processos locais); sudo no host como procedimento normal (fora do modelo de deploy e não auditável pelo Compose); entrypoint com drop de privilégios (viável, mas mistura responsabilidade de boot com runtime e aumenta complexidade do container principal).

### 3.2 Sandbox de caminhos (`ferramentas/caminhos.py`)

`resolver_caminho` resolve caminhos contra a raiz `data/sandbox/<tenant>/<department|anon>`. Controles:

- Caminho vazio rejeitado.
- `..`, absoluto fora da raiz e symlink escape bloqueados após `resolve()` + `is_relative_to`.
- Escrita exige `operacao_requer_escrita=True`/param de saída; tamanho máximo verificado quando aplicável.
- Falha retorna erro estruturado; a tool original não executa com caminho bloqueado.

### 3.3 Registro de artefatos de sessão

`@com_caminhos` passou a aceitar `escrita=True` ou `escrita=("saida", ...)`. Após execução bem-sucedida:

- considera apenas params marcados como saída (evita registrar entrada);
- também reconhece `arquivo/saida/path/caminho_saida` no resultado da tool;
- resolve caminho e só registra se estiver dentro de `raiz_sandbox(tenant)`;
- cria `SessionArtifact` com `session`, `tenant`, `employee`, nome, caminho absoluto, MIME, tamanho, tool;
- usa `get_or_create` por `(session, tenant, caminho_absoluto)` para dedupe;
- é **best-effort**: falha de registro não quebra a tool; erro da tool não gera artefato.

O modelo `SessionArtifact` (`agente_runtime/models.py`, migration `0023_session_artifact.py`) persiste metadados; o arquivo permanece na sandbox.

### 3.4 Download seguro

Endpoint: `GET /sessao/<session_id>/artefatos/<artifact_id>/download/`.

Controles, em ordem:

1. Autenticação (`@login_required`).
2. Tenant e employee do request presentes; caso contrário 403.
3. Sessão carregada por `session_id`; acesso permitido somente se a sessão pertence ao employee no tenant ou, para sessão de sistema, ao departamento no escopo do employee.
4. Artefato carregado por `artifact_id + session + tenant`; evita IDOR cross-tenant/cross-session.
5. Caminho resolvido com `Path.resolve()` e validado por `is_relative_to` na raiz da sandbox do tenant (e raiz do depto da sessão).
6. Arquivo precisa existir e ser arquivo regular; senão 404.
7. Resposta `FileResponse` com MIME, `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`.

### 3.5 CSP do chat

O renderer markdown usa marked/highlight.js/DOMPurify via CDN. Em produção, a CSP foi restrita para permitir apenas as origens necessárias (`cdn.jsdelivr.net`, `cdnjs.cloudflare.com`) em `script-src/style-src/font-src`, mantendo o restante da política.

## 4. Modelo de ameaças (resumo)

| Ameaça | Controle | Resultado esperado |
|---|---|---|
| Escrita fora da sandbox por path traversal (`../`) | `resolver_caminho` + `is_relative_to` | bloqueio com erro, sem execução |
| Absoluto fora da sandbox (`/etc/passwd`) | validação de raiz | bloqueio |
| Symlink apontando para fora | `resolve()` antes de `is_relative_to` | bloqueio |
| IDOR de download (artefato de outro tenant/sessão) | filtro por `artifact_id+session+tenant` e checagem de acesso à sessão | 403/404 |
| Leitura arbitrária de arquivo por caminho em DB | revalidação do caminho contra raiz da sandbox no download | 403 |
| App rodando como root para “resolver permissão” | opção A: root só no init efêmero | app non-root em runtime |
| Artefato fantasma por tool com erro | registro só quando retorno sem `erro` | sem metadado falso |
| Registro de entrada sensível como saída | `escrita=("saida",)`/params de saída | apenas saída registrada |
| Duplicação/ruído de artefatos | `get_or_create` por sessão+tenant+caminho | dedupe |

## 5. Evidências de teste

Testes executados em 2026-11-24 no ambiente local do workspace:

| Suíte | Foco | Comando | Resultado |
|---|---|---|---:|
| `harness_base_pme/tests/test_deploy_compose.py` | Opção A: init-data one-shot, user 0:0, chown escopado, deps, mesma imagem, sem portas | `uv run python -m pytest harness_base_pme/tests/test_deploy_compose.py -q --noconftest` | **5 passed** |
| `ferramentas/tests/test_caminhos_tenant.py` | Sandbox existente: ancoragem, traversal, absoluto, symlink, decorator, DuckDB isolado | `DJANGO_SETTINGS_MODULE=harness_base_pme.settings.dev DATABASE_URL=sqlite:////tmp/harness_test3.sqlite3 uv run python -m pytest ferramentas/tests/test_caminhos_tenant.py -q --noconftest` | **20 passed** |
| `ferramentas/tests/test_session_artifacts_seguranca.py` | Registro de artefato: sucesso, erro não registra, só saída, sem contexto não registra, fora da sandbox bloqueado, dedupe | `DATABASE_URL=sqlite:////tmp/harness_test2.sqlite3 DJANGO_SETTINGS_MODULE=harness_base_pme.settings.dev uv run python -m pytest ferramentas/tests/test_session_artifacts_seguranca.py -q` | **6 passed** |
| `interface_no_code/tests/test_session_artifact_download.py` | Download: autenticado no escopo, anônimo negado, caminho fora da sandbox negado, tenant alheio negado | `DATABASE_URL=sqlite:////tmp/harness_test2.sqlite3 DJANGO_SETTINGS_MODULE=harness_base_pme.settings.dev uv run python -m pytest interface_no_code/tests/test_session_artifact_download.py -q` | **4 passed** |

**Total das suítes de avaliação executadas:** 35 passed.

## 6. Limitações e riscos residuais

1. **Sem teste de integração de ownership no container real.** A opção A foi validada por invariantes de Compose e por inspeção; falta smoke que execute `init-data` com volume montado e verifique `uid/gid` 999 em `sandbox/locks`.
2. **Retenção/purge de artefatos.** Metadados estão no Postgres; arquivos estão no volume `./data`. A política de purge deve ser alinhada à retenção de sessão/sandbox, senão há acúmulo ou dado órfão.
3. **Caminho absoluto no DB.** O registro guarda `caminho_absoluto`; o download revalida a raiz. Ainda assim, o modelo carrega dado sensível de path interno — aceitável no escopo atual, mas exige cuidado em exportações/logs.
4. **Autorização por sessão.** O download segue o acesso à sessão; se a regra de visibilidade de sessão mudar (ex.: artefatos compartilhados entre agentes do usuário), será preciso endpoint/política específica.
5. **CSP com CDNs externas.** Permite `cdn.jsdelivr.net` e `cdnjs.cloudflare.com` para scripts de renderização; mitiga XSS melhor que antes, mas mantém dependência de supply chain dessas origens. Alternativa futura: vender assets localmente.
6. **Execução no host/OS do usuário.** Não implementado. Decisão registrada: nunca promover por “LLM não identificou risco”; cenários futuros (servidor do harness e máquina local do usuário) exigem desenho separado com allowlist, aprovação humana, auditoria e sandbox/gates.

## 7. Conclusão

A correção adota defesa em profundidade: permissão mínima no deploy (init-data efêmero root), confinamento de caminho na sandbox, registro best-effort apenas de saídas válidas, e download com validação de autenticação, escopo tenant/sessão e contenção de caminho. Os testes automatizados adicionados cobrem os principais vetores de regressão e abuso da nova superfície (registro indevido, IDOR, path fora da sandbox, acesso anônimo/cross-tenant). O risco residual principal é operacional: falta smoke de integração do container e política formal de retenção/purge dos arquivos de artefato.

## 8. Adendo 2026-11-26 — visibilidade de artefatos e erros de tool

- **`file_skill_office`** passou a registrar `SessionArtifact` após escrita bem-sucedida (best-effort), alinhando com tools que usam `@com_caminhos(..., escrita=True)`.
- **`ToolBus`** passou a auditar resultado dict com `erro` como `status=error` (antes, retorno normal com erro podia ser registrado como `done`).
- **`FerramentaNode`** passou a classificar dict-erro/`erro` como erro no `live_status` (corrige falso “ok 135 chars” na UI) e a emitir step `tool_call` antes da execução, com label para ferramenta/MCP/skill/A2A.
- **Relatório de sessão**: seção “Passos” usa fallback de `AgentTraceEvent` quando `SessionStep` está vazio, evitando “Sem passos registrados” em sessões ReAct normais.
- **Chat**: a linha de processamento exibe a etapa atual a partir de `live_status` (polling AJAX), em vez de texto estático.
- **Sandbox de arquivos**: `resolver_caminho` converte falha de `mkdir` (`OSError`) em `CaminhoBloqueado` com mensagem clara; em dev local, `data/sandbox`/`data/locks` precisam ser graváveis pelo usuário que roda a app (em Compose, `init-data` já faz chown).
