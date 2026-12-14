# Dívida de testes legados e o ratchet do CI

> Status: ativo desde `1.2.0` · Gate: `scripts/pytest_ratchet.py` · Baseline: `scripts/pytest-baseline.txt`

## Por que existe

O repositório acumulou testes escritos antes de vários endurecimentos de
produção (allowlist de binários do MCP, departamento `Geral` automático no
tenant, argv vetorial no sandbox, checagens de settings). Esses testes falham
por **divergência entre o teste antigo e o comportamento atual**, não por bug de
produção. Enquanto o CI rodava em SQLite (sem `DATABASE_URL`), boa parte deles
nem era exercitada — e a suíte completa nunca ficou verde de fato.

O ratchet congela essa dívida sem escondê-la:

- a suíte **inteira** roda no CI (Postgres real);
- falhas fora de `scripts/pytest-baseline.txt` **derrubam o PR**;
- quando uma dívida é paga, o script avisa e o baseline volta a cair.

É o mesmo desenho de `scripts/lint_ratchet.py`: dívida pode diminuir, nunca
aumentar.

## Como usar

```bash
# Gate completo (o que o CI roda)
uv run python scripts/pytest_ratchet.py

# Só relatório
uv run python scripts/pytest_ratchet.py --show

# Reduzir a dívida depois de corrigir um teste
uv run python scripts/pytest_ratchet.py --update

# Rodar um subconjunto (modo parcial: não bloqueia merge)
uv run python scripts/pytest_ratchet.py -- mcp_hub/tests/test_seguranca_stdio.py
```

Regras:

1. **Falha nova não entra no baseline no mesmo PR.** Corrija, ou abra issue e
   justifique no corpo do PR por que a dívida é aceita.
2. `--update` só pode **reduzir** a lista no PR que corrige o teste. Aumentar o
   baseline exige revisão explícita de um mantenedor.
3. Teste corrigido sai do baseline na mesma entrega (o script acusa a melhora).

## Inventário congelado (1.2.0)

Origem: run `48987875153` do CI (Postgres, suíte completa). **40 testes**.

| Grupo | Testes | Causa | Encaminhamento |
|---|---|---|---|
| Allowlist MCP | 18 (`mcp_hub/tests/test_seguranca_stdio.py`, `test_views.py`, `ferramentas/tests/test_bridge_mcp.py`) | A produção endureceu a allowlist de intenção (bloqueia `npx`, `uvx`, `node`, `python`; exige preset). Os testes esperam o comportamento antigo. | Decidir caso a caso: presets que precisam de `npx`/`uvx` devem ser cadastrados na allowlist com escopo; o resto do teste é atualizado. |
| Sandbox / permissões | 6 (`permissoes/tests/test_sandbox_runtime.py`, `test_sandbox_vm.py`) | Testes passam comando em string (virou argv vetorial) e importam `ALLOWLIST_COMANDOS`, removido do módulo. | Reescrever os testes para argv; ajustar imports. |
| Departamento `Geral` automático | 5 (`multi_tenant/tests/test_isolamento_multitenant.py`, `interface_no_code/test_organograma.py`, `test_gestao.py::test_departamento_criar_e_duplicado_rejeitado`) | `Tenant.save()` cria o departamento `Geral`; os testes assumem que só existe o que criaram. | Filtrar por nome/`is_system_base` ou contar a partir do estado real. |
| `test_gestao` legado | 4 (`interface_no_code/test_gestao.py`) | Fluxos antigos (BYOK com orçamento, redirecionamentos, aviso de IA) divergem das telas atuais. | Atualizar os testes ou aposentar com justificativa. |
| `test_pl2338_nao_e_lei` | 4 (`tests/test_pl2338_nao_e_lei.py`) | O teste varre o próprio repo e casa com a própria docstring (que cita a norma proibida para negá-la) e com textos de governança que fazem o mesmo. | Excluir o próprio arquivo e exigir contexto afirmativo no regex. |
| `test_resolver_caminho` | 2 (`ferramentas/tests/test_resolver_caminho.py`) | `ferramentas/caminhos.py` passou a resolver caminho antes de comparar; os cenários não levantam mais `CaminhoBloqueado`. | Rever os cenários (raiz inativa, cross-tenant) contra o contrato atual. |
| Seed de presets | 1 (`mcp_hub/tests/test_copilot.py::test_busca_vazia_retorna_todos`) | A busca depende de presets semeados no banco de teste. | Semear no fixture ou construir os presets no teste. |

## Corrigidos no 1.2.0 (saíram do baseline)

| Teste | Correção |
|---|---|
| `harness_base_pme/tests/test_env_e_rede.py::test_toda_variavel_lida_pelos_settings_existe_no_env_example` | `.env.example` ganhou `SANDBOX_BASE`, `LOCK_DIR` e `LANGGRAPH_CHECKPOINTER_SQLITE`. |
| `harness_base_pme/tests/test_settings_prod.py::test_configuracao_saudavel_passa` | O check de CACHES só lê o backend do processo quando o próprio settings está em produção (`DEBUG=False`), em vez de reprovar uma função pura por causa do ambiente de teste. |

## Fechamento

Cada grupo acima deve virar uma issue com o motivo e o critério de aceite. A
meta é zerar o baseline; até lá, o ratchet garante que o número só cai.

## Pagamento parcial (14/12/2026) — 40 → 1

O PR `fix/testes-vermelhos-preexistentes` (feature 037) pagou 39 das 40 dívidas.
O que era "teste desatualizado" revelou **dois bugs de produção**, corrigidos na
mesma entrega:

| Grupo pago | Como |
|---|---|
| Allowlist MCP (18) | `mcp_stdio` passou a reusar só a camada de segurança de argv (metacaractere/atribuição de env). A allowlist de binário e a raiz `/sandbox` do contêiner não se aplicam a binários e caminhos do host — era isso que bloqueava todo servidor MCP (inclusive `python` absoluto). |
| Sandbox / permissões (6) | `run_command` aceita string (contrato da interface) e normaliza com `shlex`, em vez de iterar caracteres (`Binário 'r'`). `PermissaoNegada` virou uma classe única: o interceptador reusa a de `permissoes.execucao`, então o `except` volta a capturar. |
| Departamento `Geral` (5) | Já passavam com o ambiente do CI (`DEBUG=True`); a falha local era o `.env` com `DEBUG=False` forçando Redis. `settings/dev.py` agora fixa `CACHES` locmem. |
| `test_gestao` legado (4) | Contrato real: `api_key` obrigatória no modelo LLM, BYOK sem orçamento (plano único ilimitado), DNS do conector MCP mockado e aviso de IA não conectada restaurado no template. |
| `test_resolver_caminho` (2) | Mesma causa do grupo `Geral` (cache/Redis); passam com o ambiente do CI. |
| Seed de presets (1) | Passou com o Postgres de teste e o ambiente do CI. |
| `test_pl2338_nao_e_lei` (3 de 4) | Docs de governança reescritos; restou o auto-match do próprio arquivo de teste (ver abaixo). |

### Dívida restante (1)

`tests/test_pl2338_nao_e_lei.py::test_nao_afirma_pl_2338_como_lei[tests/test_pl2338_nao_e_lei.py]`
— o teste varre o repo e **casa com a própria docstring**, que cita os padrões
proibidos para negá-los, e o regex `PL\s+2338.*Lei` (IGNORECASE) casa frases
legítimas como "projeto de lei".

`tests/**` não está em `allowedPaths` do `.reversa/reversa-config.json`, então a
correção (regex específico de "Lei 15.160" + autoexclusão do próprio arquivo)
está pronta em `_reversa_forward/037-correcoes-prs-e-testes-vermelhos/tdd.md`
(T07-B) e aguarda autorização de escrita.

