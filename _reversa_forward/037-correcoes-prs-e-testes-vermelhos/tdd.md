# TDDs precisos — red → green

> Feature 037 · cada caso abaixo foi escrito para **falhar antes** da correção
> e passar depois. Ambiente de referência: `DEBUG=True`,
> `CELERY_TASK_ALWAYS_EAGER=True` e PostgreSQL de teste
> (`DATABASE_URL=postgres://…@127.0.0.1:5433/harness_base_pme`).

## TDD-01 — `run_command` valida argv, não caracteres

**Arquivos:** `permissoes/tests/test_sandbox_runtime.py`,
`permissoes/tests/test_sandbox_vm.py`
**Produção:** `permissoes/sandbox.py`, `permissoes/sandbox_vm.py`,
`permissoes/interceptador.py`

| Caso | Dado | Então | Antes (vermelho) | Depois (verde) |
|------|------|-------|------------------|----------------|
| T01.1 | `run_command("cid", "rm -rf /")` | `PermissaoNegada` casando `allowlist`; runner não chamado | `PermissaoNegada: Binário 'r'…` (iterou caracteres) | passa |
| T01.2 | `run_command("cid", "mkdir /etc/passwd")` | `PermissaoNegada` casando `fora do sandbox` | `Binário 'm'…` | passa |
| T01.3 | `run_command("cid", "mkdir /sandbox/x")` | runner chamado com `["docker","exec","cid","mkdir","/sandbox/x"]` | `Binário 'm'…` | passa |
| T01.4 | `run_command("vm", "rm -rf /")` | `PermissaoNegada`; nenhum SSH | `Binário 'r'…` | passa |
| T01.5 | `run_command("vm", "pytest --version")` | `exit_code=0`; argv SSH contém `pytest` | `ImportError: ALLOWLIST_COMANDOS` | passa |
| T01.6 | `run_command("cid", 'git diff "a b"')` | `shlex.split` preserva o argumento `a b` | string virou 5 tokens/caracteres | passa |

**Invariante de segurança:** `python` continua **proibido** como binário
(gateway Turing-completo); por isso os casos de caminho usam `mkdir`, que é
allowlist de intenção. O teste antigo usava `python` e mascarava a regra.

## TDD-02 — MCP STDIO × núcleo unificado

**Arquivo de teste:** `mcp_hub/tests/test_seguranca_stdio.py` (somente leitura)
**Produção:** `permissoes/mcp_stdio.py`, `permissoes/execucao.py`

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T02.1 | `validar_comando_stdio("npx", ["--yes","meu-servidor"])` | retorna sem exceção | `ComandoMcpBloqueado` (núcleo negou `npx`) | passa |
| T02.2 | idem para `uvx`, `uv`, `node`, `deno`, `python`, `python3`, `/home/…/python` | retorna | bloqueado | passa |
| T02.3 | `validar_comando_stdio("bash", [])` | `ComandoMcpBloqueado` + `SecurityEvent` | passa (já bloqueado) | mantém |
| T02.4 | `validar_comando_stdio("python", ["-c","print(1)"])` | bloqueado | passa (já bloqueado) | mantém |
| T02.5 | `validar_comando_stdio("npx", ["-y","servidor;rm -rf /"])` | bloqueado por metacaractere | bloqueado pelo motivo errado (binário) | bloqueado pelo motivo certo |
| T02.6 | `validar_comando_stdio("npx", ["/tmp/dados"])` | permitido (caminho do host é legítimo para MCP) | bloqueado | passa |
| T02.7 | `ferramentas/tests/test_bridge_mcp.py` (2 casos) | sobe servidor MCP via `sys.executable` | bloqueado | passa |

**Design:** extrair `validar_seguranca_argv()` (metacaracteres + atribuição de
env) no núcleo; `validar_execucao()` passa a chamá-lo. `mcp_stdio` usa **só**
essa camada — a allowlist de binário dele é mais restrita e o path do host não
é o path do contêiner.

## TDD-03 — aviso de IA não conectada no chat

**Arquivo:** `interface_no_code/test_gestao.py::test_chat_avisa_quando_ia_nao_conectada`
**Produção:** `interface_no_code/templates/interface_no_code/chat_agente.html`

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T03.1 | GET `/chat/` sem chave BYOK | 200 e contém "ainda não está conectada" | string sumiu do template | passa |
| T03.2 | chave BYOK configurada | string ausente | passa (já) | mantém |

A view já injeta `ia_nao_conectada`; faltava o template consumir a variável.

## TDD-04 — modelo LLM exige chave

**Arquivo:** `interface_no_code/test_gestao.py`
**Produção:** `interface_no_code/forms.py` (já exige `api_key`)

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T04.1 | POST `llm_config_novo` com `provider`, `model_name`, `is_active` | 200, `TenantModelConfig` **não** criado | 200 seguido de teste esperando 302 (teste velho) | teste atualizado |
| T04.2 | POST com `api_key` | 302 e registro criado | 200 (teste velho) | passa |
| T04.3 | segundo POST ativo | apenas 1 ativo | passa | mantém |

## TDD-05 — BYOK sem orçamento

**Arquivo:** `interface_no_code/test_gestao.py::test_byok_atualizado`

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T05.1 | POST com `max_monthly_budget=1234.50` | 302, plano/provedor/modelo salvos, `max_monthly_budget is None` | `TypeError: float(None)` | passa |

O formulário novo (`ByokForm`) não expõe orçamento: o produto passou a ter
plano único open-source ilimitado. O teste codifica o contrato antigo.

## TDD-06 — MCP SSE valida DNS

**Arquivo:** `interface_no_code/test_gestao.py::test_mcp_negado_funcionario_e_criado_por_supervisor`
+ novo `test_mcp_connector_recusa_host_sem_dns`
**Produção:** `mcp_hub/models.py::clean` (já valida; não editar — fora de `allowedPaths`)

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T06.1 | funcionário GET `/mcp/` | 403 | passa | mantém |
| T06.2 | supervisor POST SSE com DNS mockado | 302 e conector criado | 200 (`mcp.github.com` não resolve) | passa |
| T06.3 | supervisor POST SSE com host `.invalid` | 200, nenhum conector, erro de DNS | não existia | passa |

## TDD-07 — PL 2338 não é Lei 15.160

**Produção:** `docs/governanca/{README,base-normativa,pl2338}.md`

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T07.1 | regex `PL\s+2338.*Lei` (IGNORECASE) nos docs | nenhuma ocorrência | 4 linhas casavam | passa |
| T07.2 | regex `Lei\s*15\.160` nos docs | nenhuma ocorrência | 1 linha casava | passa |

**T07-B (bloqueado):** `tests/test_pl2338_nao_e_lei.py` casa consigo mesmo
(docstring cita os padrões proibidos) e o padrão `PL 2338.*Lei` é largo demais
(casa "projeto de lei"). Correção exige autorização para editar `tests/**`:

```python
PATTERNS_PROIBIDOS = [
    re.compile(r"Lei\s*n?º?\s*15\.160", re.IGNORECASE),
    re.compile(r"PL\s+2338[^\n]*\bLei\s*n?º?\s*15\.160", re.IGNORECASE),
]
# em _arquivos_do_repo():
if caminho.resolve() == Path(__file__).resolve():
    continue
```

## TDD-08 — cache de desenvolvimento não depende do `.env`

**Arquivo:** `harness_base_pme/tests/test_settings_cache.py`
**Produção:** `harness_base_pme/settings/dev.py`

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T08.1 | settings de dev carregadas com `.env` `DEBUG=False` | backend contém `LocMemCache` | Redis (`ConnectionError`) | passa |

`base.py` decide `CACHES` no import; `dev.py` só troca `DEBUG` depois. O
override explícito em `dev.py` fecha a inconsistência.

## TDD-09 — testes de sandbox herméticos

**Arquivos:** `permissoes/tests/test_sandbox_runtime.py`,
`interface_no_code/tests/test_session_artifact_download.py`

| Caso | Dado | Então | Antes | Depois |
|------|------|-------|-------|--------|
| T09.1 | fixture de workspace | usa `tmp_path` via `settings.BASE_DIR` | `PermissionError` em `data/sandbox` (uid 999) | passa em qualquer host |
| T09.2 | download de artefato | `SANDBOX_BASE` apontando para `tmp_path` | `PermissionError` | passa |

## Comandos de verificação

```bash
DEBUG=True CELERY_TASK_ALWAYS_EAGER=True \
DATABASE_URL='postgres://harness:…@127.0.0.1:5433/harness_base_pme' \
uv run python -m pytest \
  permissoes/tests/test_sandbox_runtime.py \
  permissoes/tests/test_sandbox_vm.py \
  mcp_hub/tests/test_seguranca_stdio.py \
  mcp_hub/tests/test_views.py \
  ferramentas/tests/test_bridge_mcp.py \
  interface_no_code/test_gestao.py \
  interface_no_code/tests/test_session_artifact_download.py \
  harness_base_pme/tests/test_settings_cache.py -q

uv run ruff check .
uv run ruff format --check <arquivos alterados>
uv run python scripts/validate_traceability.py
```
