# Ações — 038

> Status: implementação concluída · 14/12/2026 · PR `fix/mcp-politica-e-pages`

| ID | Ação | Arquivos | Status |
|----|------|----------|--------|
| A01 | Dispatch de autorização por origem (MCP ≠ tool comum) | `agente_runtime/grafo/politica_guardrails.py` | ✅ |
| A02 | `verificar_mcp` bloqueia conector sem preset sob allowlist positiva | `agente_runtime/grafo/politica_guardrails.py` | ✅ |
| A03 | Bridge MCP filtra pela política na montagem e carimba metadados | `ferramentas/bridge_mcp.py` | ✅ |
| A04 | `executar()` relê a política e falha fechado antes da sessão MCP | `ferramentas/bridge_mcp.py` | ✅ |
| A05 | Política ativa no contexto da sessão (`_contexto`) | `agente_runtime/grafo/runtime_react.py` | ✅ |
| A06 | `montar_tools` repassa a política ao bridge | `agente_runtime/ferramentas.py` | ✅ |
| A07 | `FerramentaNode` usa o dispatch por origem | `agente_runtime/grafo/nodes/ferramenta_node.py` | ✅ |
| A08 | `CLAUDE.md` sem tag Liquid (Pages verde) | `CLAUDE.md` | ✅ |
| A09 | Cenários MCP existentes criam política ativa | `ferramentas/tests/test_bridge_mcp.py` | ✅ |
| A10 | TDDs red→green | `agente_runtime/tests/test_mcp_politica_ia.py`, `ferramentas/tests/test_bridge_mcp_politica.py`, `harness_base_pme/tests/test_jekyll_pages.py` | ✅ |
| A11 | Remover o bridge MCP duplicado sem política | `mcp_hub/services/bridge.py` | ⛔ fora de `allowedPaths` |

## Evidência

```text
$ pytest agente_runtime/tests/test_mcp_politica_ia.py \
         ferramentas/tests/test_bridge_mcp_politica.py \
         harness_base_pme/tests/test_jekyll_pages.py \
         agente_runtime/tests/test_politica_guardrails.py
53 passed
```

## Regra registrada

**Presença ≠ autorização.** Estar na biblioteca do tenant (ou vinculado ao
agente) não ativa um MCP: a política ativa é o mapa, e a ausência dela é
fail-closed — nem montagem, nem execução.
