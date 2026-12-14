# Requisitos — Correções dos PRs abertos e dos testes vermelhos

> Feature 037 · ciclo forward · Confiança: 🟢 CONFIRMADO (código, testes e CI lidos)
> Origem: pedido de Eli em 14/12/2026 — "analisar os PRs abertos, criar os TDDs
> precisos para atender segurança e funcionalidade e corrigir todos os pontos
> com erro".

## Contexto

Quatro PRs estavam abertos (#2, #3, #4, #38). O baseline da suíte
(`scripts/pytest-baseline.txt`) congelava 40 falhas; ao rodar com o mesmo
ambiente do CI (`DEBUG=True` + PostgreSQL) restaram 5 grupos vermelhos, dois
deles **bugs reais de produção** (sandbox `run_command` e allowlist MCP).

## Requisitos funcionais

| ID | Requisito | Prioridade |
|----|-----------|------------|
| RF-01 | `SandboxDocker.run_command`/`SandboxVM.run_command` aceitam o comando como **string** (contrato da interface) e validam argv vetorial de verdade | Must |
| RF-02 | Servidores MCP STDIO com preset aprovado (`npx`, `uvx`, `node`, `python`…) voltam a subir, sem perder as travas de segurança (metacaracteres, código embutido, binário proibido) | Must |
| RF-03 | O chat avisa "IA ainda não está conectada" quando falta chave/modelo, e some ao configurar | Must |
| RF-04 | Configurar modelo LLM exige `api_key` (fail-closed) e mantém o modelo ativo único | Must |
| RF-05 | BYOK reflete o plano único open-source: orçamento mensal não é configurável (`None`) | Must |
| RF-06 | Conector MCP SSE/HTTP recusa hostname que não resolve DNS e aceita hostname válido | Must |
| RF-07 | Documentação de governança não afirma que o PL 2338 é a Lei 15.160/2025 | Must |
| RF-08 | `DEBUG=True` em `settings/dev.py` usa cache locmem, mesmo com `DEBUG=False` no `.env` | Must |
| RF-09 | Testes de sandbox não dependem de `data/sandbox` gravável no host | Should |
| RF-10 | Decidir destino dos PRs #2, #3, #4 (superados, rebase ou port pontual) | Should |

## Requisitos de segurança

| ID | Requisito | Garantia |
|----|-----------|----------|
| RS-01 | Nenhum binário fora da allowlist de intenção executa na sandbox | `PermissaoNegada`, runner não chamado |
| RS-02 | Nenhum caminho fora de `/sandbox` é aceito em `run_command` | `PermissaoNegada` antes do runner |
| RS-03 | Validação MCP continua barrando shell (`;`, `|`, `$(...)`), byte nulo, `..`, código embutido (`-c`, `--eval`, `deno eval`) e binário fora de `COMANDOS_MCP_PERMITIDOS` | `ComandoMcpBloqueado` + `SecurityEvent` |
| RS-04 | Modelo LLM sem chave não é criado | form inválido, nenhum registro |
| RS-05 | Conector MCP com host que não resolve não é salvo | form inválido, nenhum registro |
| RS-06 | O núcleo de validação de execução continua sendo **um único registry** (`permissoes.execucao`) | MCP reusa as checagens de segurança, não duplica |

## Fora de escopo

- `tests/test_pl2338_nao_e_lei.py` está fora de `allowedPaths` do
  `.reversa/reversa-config.json`; a correção do regex/autoexclusão precisa de
  autorização de Eli (ver `tdd.md`, TDD-07-B).
- Mexer nos branches dos PRs #2/#4 sem autorização de quem os abriu.

## Rastreabilidade

- `permissoes/sandbox.py`, `permissoes/sandbox_vm.py`, `permissoes/execucao.py`,
  `permissoes/interceptador.py`, `permissoes/mcp_stdio.py`
- `harness_base_pme/settings/dev.py`, `harness_base_pme/tests/test_settings_cache.py`
- `interface_no_code/templates/interface_no_code/chat_agente.html`,
  `interface_no_code/test_gestao.py`
- `permissoes/tests/test_sandbox_runtime.py`, `permissoes/tests/test_sandbox_vm.py`
- `docs/governanca/README.md`, `docs/governanca/base-normativa.md`,
  `docs/governanca/pl2338.md`
- `scripts/pytest-baseline.txt`
