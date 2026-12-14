# TDD — 038: MCP governado pela política + Pages sem Liquid

> Testes escritos **antes** da correção. Vermelho → verde registrado abaixo.

## Red (antes da correção)

```text
$ pytest agente_runtime/tests/test_mcp_politica_ia.py \
         ferramentas/tests/test_bridge_mcp_politica.py \
         harness_base_pme/tests/test_jekyll_pages.py

ERROR agente_runtime/tests/test_mcp_politica_ia.py
  ImportError: cannot import name 'verificar_autorizacao_tool'

ERROR ferramentas/tests/test_bridge_mcp_politica.py (7)
  (produção ainda monta MCP sem consultar a política)

FAILED harness_base_pme/tests/test_jekyll_pages.py::test_markdown_publicado_nao_tem_tag_liquid
  CLAUDE.md:47: - URLs: ... (tags de template Django `{% url %}`, ...)
```

O vermelho do Pages reproduz **exatamente** o erro do GitHub Pages do commit
`0385303` (`Liquid syntax error (line 47): Unknown tag 'url'`).

## Garantias e testes

| ID | Garantia | Teste |
|----|----------|-------|
| RF-01/03/04/05 | Preset/categoria liberados; proibido prevalece; fora da lista bloqueia | `agente_runtime/tests/test_mcp_politica_ia.py` (5) + `ferramentas/tests/test_bridge_mcp_politica.py` (4) |
| RF-02 | Sem política ativa nada é montado/executado | `test_mcp_sem_politica_ativa_nao_e_montado` (não abre sessão MCP) + `test_execucao_sem_politica_ativa_falha_antes_de_abrir_sessao` |
| RF-06 | Conector sem preset sob allowlist positiva | `test_conector_sem_preset_bloqueado_quando_politica_tem_lista_positiva` |
| RF-07 | Nome `mcp_*` sem metadados de origem | `test_mcp_sem_metadados_de_origem_falha_fechado` |
| RF-08 | Dispatch por origem (MCP ≠ tool comum) | `test_tool_nao_mcp_continua_na_regra_de_tools` + `test_mcp_liberado_por_preset_e_categoria_executa` |
| RF-09 | Política relida na execução | `test_execucao_com_politica_liberada_chama_o_servidor` (e o negativo acima) |
| RF-10 | Pages sem tag Liquid | `harness_base_pme/tests/test_jekyll_pages.py` |

## Implementação

| Arquivo | Mudança |
|---|---|
| `agente_runtime/grafo/politica_guardrails.py` | `verificar_autorizacao_tool()` (dispatch por origem) + `verificar_mcp()` bloqueia conector sem preset sob allowlist |
| `ferramentas/bridge_mcp.py` | `_politica_do_tenant()`, `_preset_e_categoria()`, `_autorizacao_mcp()`; montagem filtra pela política e carimba metadados (`tool_origin`, `mcp_preset_id`, `mcp_categoria`); `executar()` relê a política e falha fechado |
| `agente_runtime/grafo/nodes/ferramenta_node.py` | `_bloqueio_de_politica` usa o dispatch por origem |
| `agente_runtime/grafo/runtime_react.py` | `_contexto()` leva a política ativa para a montagem das tools |
| `agente_runtime/ferramentas.py` | `montar_tools()` passa a política ao bridge MCP |
| `CLAUDE.md` | Tag de template Django descrita sem `{%` (Pages volta a construir) |
| `ferramentas/tests/test_bridge_mcp.py` | Cenários existentes criam política ativa (o bridge agora é fail-closed) |

## Green

```text
$ pytest agente_runtime/tests/test_mcp_politica_ia.py \
         ferramentas/tests/test_bridge_mcp_politica.py \
         harness_base_pme/tests/test_jekyll_pages.py \
         agente_runtime/tests/test_politica_guardrails.py
53 passed
```
