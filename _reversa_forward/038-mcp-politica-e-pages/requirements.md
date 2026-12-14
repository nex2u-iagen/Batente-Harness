# Requisitos — 038: MCP governado pela Política de IA + build do Pages

> Feature 038 · 14/12/2026 · base `main` (`0385303`) · Confiança: 🟢 CONFIRMADO

## Contexto

Observação do Eli: **os MCPs chegam a todos os tenants** (biblioteca da empresa,
presets `system_base` semeados), mas **só ficam ativos** os que estão:

1. **liberados pela Política de IA** do tenant; e
2. **vinculados ao agente**.

A política é o **mapa do que pode e tem autorização**. O que a investigação
encontrou no caminho real de execução:

| Fato | Evidência |
|---|---|
| `verificar_mcp()` existe e descreve as regras de preset/categoria | `agente_runtime/grafo/politica_guardrails.py` |
| **Nenhum ponto do código chama `verificar_mcp()`** | `grep -rn verificar_mcp` só acha a definição |
| Tools MCP nascem **sem** `metadata.tool_category` | `ferramentas/bridge_mcp.py` (`StructuredTool.from_function` sem `metadata`) |
| `FerramentaNode` julga **toda** tool por `verificar_tool` | `ferramenta_node.py::_bloqueio_de_politica` |
| `verificar_tool` com `categoria=None` falha fechado | "Tool ... sem categoria declarada" |

Consequência dupla:

- **Funcional:** MCP liberado pela política **nunca executa** — cai no guardrail
  errado (tool sem categoria), não na seção MCP da política.
- **Segurança:** a lista de presets proibidos/permitidos e as categorias MCP
  **não são aplicadas em lugar nenhum**; qualquer correção ingênua (carimbar
  categoria "mcp") liberaria todos os presets, ignorando o mapa.

Segunda observação, do commit `0385303` na `main`: o job
`pages-build-deployment` falha com
`Liquid syntax error (line 47): Unknown tag 'url'` porque `CLAUDE.md:47` cita
`{% url %}`. Jekyll interpreta a tag mesmo em code span. O CI (`CI`) está verde;
o que falha é o Pages.

## Requisitos funcionais

| ID | Requisito | Prioridade |
|----|-----------|------------|
| RF-01 | Tool MCP só executa se vinculada ao agente **e** liberada pela política ativa (preset + categoria) | Must |
| RF-02 | Sem política ativa, MCP não é montado nem executado (fail-closed) | Must |
| RF-03 | Preset proibido prevalece sobre o permitido | Must |
| RF-04 | Preset fora da lista permitida → bloqueado | Must |
| RF-05 | Categoria MCP fora da lista → bloqueado | Must |
| RF-06 | Com allowlist de presets, conector sem preset de origem → bloqueado (inidentificável) | Must |
| RF-07 | Tool chamada `mcp_*` sem metadados de origem → bloqueada (não herda liberação global) | Must |
| RF-08 | Authorização por origem na execução: MCP pela seção MCP, demais por `verificar_tool` | Must |
| RF-09 | `executar()` relê a política: vínculo antigo não sobrevive à mudança de política | Must |
| RF-10 | Nenhum `.md` publicado pelo Pages contém tag Liquid (`{%`) | Must |

## Não-objetivos

- Mergear/fechar PRs (#38, #39, #3, #2, #4) — decisão do Eli.
- Unificar os dois bridges MCP (`mcp_hub/services/bridge.py` é cópia morta):
  `mcp_hub/**` está fora de `allowedPaths`.
- Zerar o baseline de testes (dívidas em `tests/**` e `mcp_hub/**`).

## Bloqueios

| Caminho | Por quê |
|---|---|
| `mcp_hub/services/bridge.py` | Contém um segundo `tools_mcp_para_agente` **sem** a política e sem chamadores. Só pode ser removido com `mcp_hub/**` liberado. |
| `tests/**`, `mcp_hub/**` | Fora de `allowedPaths` (dívidas de baseline da feature 037). |

## Triagem dos PRs (estado em 14/12/2026)

| PR | Base | CI | Diagnóstico |
|---|---|---|---|
| **#38** `fix/p0-sandbox-output-guardrail` | `main` | ✅ 4/4 (`Ruff`, `Deploy`, `Testes`, `Evals offline`) | Pronto. 13 tarefas reais marcadas; os `[ ]` restantes são o template do PR. Toca `ferramenta_node.py` e `runtime_react.py`, mas em trechos diferentes desta feature. |
| **#39** `fix/testes-vermelhos-preexistentes` | `main` | ✅ 3/3 | Pronto; baseline 40 → 2. Esta branch nasce dele. |
| **#3** `docs/piloto-readiness` | `main` | nunca rodou, `DIRTY` | Precisa rebase (conflitos em `.github/*`, `.gitignore`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/governanca/gestao-branches.md`, `scripts/setup_leigo.sh`) e remover a impressão de **prefixo de segredo** no stdout do setup (`DJANGO_SECRET_KEY` 20 chars, `POSTGRES_PASSWORD` 8, `VAULT_TOKEN`/`E2B_API_KEY` 4). |
| **#4** `fix/sandbox-artefatos-relatorio` | `dev` (113 atrás) | nunca rodou | **Superado**: artefatos e doc já em `main` (`6077145`). Fechar. |
| **#2** `fix/chat-object-object` | `dev` (113 atrás) | nunca rodou | **Superado**: `_texto_conteudo` + render com `marked`/`DOMPurify` já em `main`. Fechar. |
| `main` @ `0385303` | — | CI ✅ / Pages ❌ | O "erro" é o `pages-build-deployment`: `Liquid syntax error (line 47): Unknown tag 'url'` em `CLAUDE.md`. Corrigido nesta feature. |

