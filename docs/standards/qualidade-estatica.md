# Qualidade estática: lint com ratchet, sem type checker no CI (T191)

> Decisão registrada em `_reversa_forward/008-alta-coesao-baixo-acoplamento/production-hardening.md` (T191).
> Aplicável a todo o repositório. Complementa `docs/standards/python.md` e `docs/standards/cicd.md`.

## 1. O que o CI exige hoje

| Gate | Comando | Escopo |
|------|---------|--------|
| Sintaxe/undefined/redefined | `uv run ruff check .` | repositório (select `E9,F63,F7,F82,F811`) |
| Formatação | `uv run ruff format --check <apps>` | apps, sem `migrations/` |
| Dívida não pode crescer | `uv run python scripts/lint_ratchet.py` | seleção estrita `E,F,W,B,UP,I` |

Versão do ruff: fixada em `uv.lock` (`ruff>=0.16.0`, grupo `dev`) — o resultado é reproduzível.

## 2. Decisão: por que não há mypy/pyright no CI

**Decisão: não adotar type checker estático no CI agora.** Não é esquecimento; é escolha com prazo.

- **Escala do passivo**: o repositório tem ~5.000 linhas de app com type hints *parciais* e
  integrações sem stubs (LangGraph, LangChain, OpenTelemetry).
  Ligar `mypy`/`pyright` em modo estrito hoje produziria centenas de erros sem um caminho
  viável para zerar — o CI ficaria vermelho ou o gate precisaria de uma lista de
  exclusões que ninguém mantém.
- **Retorno marginal baixo no curto prazo**: o Django resolve tipos por duck typing em
  views/forms/serializers; o ganho de um type checker está concentrado nas bordas de serviço
  (assinaturas), que hoje são cobertas por type hints + testes de contrato.
- **Custo de manutenção**: um type checker divergente do `ruff` cria duas listas de dívida
  e um segundo debate por PR.

**Quando reconsiderar** (qualquer um dos gatilhos):
1. o `ruff` estrito chegar a zero (o ratchet mostra a tendência);
2. aparecer um serviço externo com stubs oficiais usados em código de produção;
3. dois ou mais bugs da mesma classe passarem a ser capturados só por tipos.

** meanwhile**: checagem pontual e ad-hoc quando fizer sentido, sem virar gate:
`uvx mypy caminho/arquivo.py --ignore-missing-imports`.

## 3. O ratchet: a dívida pode cair, nunca subir

O baseline vive em `scripts/lint-baseline.txt` (gerado, não editado à mão) e hoje registra
**236 achados** na seleção `E,F,W,B,UP,I` — sendo `E501` (linha longa, 131), `F841`
 variável atribuída e nunca usada, 43) e `F401` (import não usado, 38) a maioria.

```bash
uv run python scripts/lint_ratchet.py            # gate: falha se algo aumentar
uv run python scripts/lint_ratchet.py --show     # relatório por regra
uv run python scripts/lint_ratchet.py --update   # congela o progresso (só com o PR que reduziu)
```

Regras do ratchet (para não virar mais um número decorativo):

1. `--update` só é aceito no PR que **reduz** a dívida, junto da alteração que reduziu.
2. Contagem por regra, não só total: aumentar uma regra e reduzir outra não compensa.
3. O baseline não é gate de estilo; estilo é `ruff format` (obrigatório, sem baseline).

## 4. Ordem sugerida para pagar a dívida (quando for a vez)

| Ordem | Regra | Por quê |
|-------|-------|---------|
| 1 | `F401`/`I001` | `--fix` automático em lote; libera leitura e elimina ruído do gate |
| 2 | `E501` | combina com `ruff format` (linha 100) |
| 3 | `F841` | código morto real (encontramos um bug de log assim no T182) |
| 4 | `UP*` | modernização (`datetime.UTC`, `X | None`, `open()`) |
| 5 | `B9*` | `raise ... from`, `zip(strict=)`, `pytest.raises(Exception)` |
| 6 | `F403/F405` | star-import em settings — tratar junto de um `settings/` mais explícito |

> O commit que pays a deuda deve trazer o `--update` correspondente; caso contrário o gate
> falha e o PR não passa.
