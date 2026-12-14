# Ações — Feature 037

> Status: implementação concluída · 14/12/2026 · PR #39

| ID | Ação | Arquivos | Status |
|----|------|----------|--------|
| A01 | `run_command` normaliza string→argv com `shlex` nos três provedores | `permissoes/sandbox.py`, `permissoes/sandbox_vm.py`, `permissoes/sandbox_microvm.py`, `permissoes/interceptador.py` | ✅ |
| A02 | Unificar `PermissaoNegada` (interceptador reusa a classe de `execucao`) | `permissoes/interceptador.py` | ✅ |
| A03 | Extrair `validar_seguranca_argv` e usar no MCP STDIO (sem allowlist/path de contêiner) | `permissoes/execucao.py`, `permissoes/mcp_stdio.py` | ✅ |
| A04 | Restaurar aviso "IA ainda não está conectada" no chat | `interface_no_code/templates/.../chat_agente.html` | ✅ |
| A05 | Alinhar testes ao contrato real: `api_key` obrigatória, BYOK sem orçamento | `interface_no_code/test_gestao.py` | ✅ |
| A06 | Teste de DNS do conector MCP com mock + caso negativo `.invalid` | `interface_no_code/test_gestao.py` | ✅ |
| A07 | Reescrever docs de governança sem casar os padrões proibidos | `docs/governanca/{README,base-normativa,pl2338}.md` | ✅ |
| A08 | `CACHES` locmem explícito no settings de dev | `harness_base_pme/settings/dev.py` | ✅ |
| A09 | Testes de sandbox herméticos (`tmp_path`/`SANDBOX_BASE`) | `permissoes/tests/test_sandbox_runtime.py`, `interface_no_code/tests/test_session_artifact_download.py` | ✅ |
| A10 | Baseline do ratchet: 40 → 2 | `scripts/pytest-baseline.txt` | ✅ |
| A11 | Corrigir regex/autoexclusão de `tests/test_pl2338_nao_e_lei.py` | fora de `allowedPaths` | ⛔ bloqueado |
| A12 | Testes isolam o departamento `Geral` automático (banco novo semeia presets MCP) | `interface_no_code/test_gestao.py`, `interface_no_code/test_organograma.py`, `multi_tenant/tests/test_isolamento_multitenant.py` | ✅ |
| A13 | `test_resolver_caminho` prova o contrato atual (raiz inativa/ausente cai na sandbox do tenant) | `ferramentas/tests/test_resolver_caminho.py` | ✅ |
| A14 | Documentar o pagamento e as 2 dívidas restantes | `docs/divida-testes-legados.md` | ✅ |

## Evidência local (banco novo, `--create-db`)

```text
$ pytest ferramentas/tests/ interface_no_code/test_gestao.py \
         interface_no_code/test_organograma.py multi_tenant/tests/
→ todos passaram

$ pytest permissoes/tests/ mcp_hub/tests/test_seguranca_stdio.py \
         mcp_hub/tests/test_views.py mcp_hub/tests/test_copilot.py \
         ferramentas/tests/test_bridge_mcp.py interface_no_code/tests/test_session_artifact_download.py \
         harness_base_pme/tests/test_settings_cache.py tests/test_pl2338_nao_e_lei.py
→ única falha: test_pl2338_nao_e_lei.py[test_pl2338_nao_e_lei.py] (auto-match)
→ e test_copilot.py::test_busca_vazia_retorna_todos (paginação; mcp_hub fora de allowedPaths)

$ ruff check .                    → All checks passed!
$ ruff format --check <alterados> → 93 files already formatted
$ validate_traceability.py        → 726 arquivos válidos
$ lint_ratchet.py                 → 229 = baseline
```

**Lição registrada:** rodar o subconjunto com banco reciclado (`--reuse-db`)
esconde o defeito; a reprodução válida é `--create-db`, como o CI faz.

## Bloqueios (ação de Eli)

1. **`tests/**`** não está em `.reversa/reversa-config.json > allowedPaths`.
   Liberar permite corrigir o auto-match de `tests/test_pl2338_nao_e_lei.py`
   (código pronto em `tdd.md`, T07-B).
2. **`mcp_hub/**`** não está liberado — `test_busca_vazia_retorna_todos` falha
   por paginação da lista de MCPs com presets semeados.
