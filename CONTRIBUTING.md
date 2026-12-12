# Como Contribuir com o Batente

Obrigado por se interessar em contribuir com o **Batente**! Este documento explica como você pode ajudar a melhorar a plataforma, por que usamos a licença AGPL v3 + CLA, e quais são as regras para contribuições.

---

## Sobre o Projeto

O **Batente** é uma plataforma multi-tenant de agentes de IA no-code para PMEs brasileiras, com governança de IA, conformidade LGPD/PL 2338 e ISO/IEC 42001:2023.

Nosso objetivo é manter o harness sempre aberto para PMEs, evitando que grandes empresas explorem o código sem retribuir, ao mesmo tempo em que permitimos que o projeto seja sustentado via hospedagem gerenciada e suporte comercial.

---

## Licenciamento: AGPL v3 + CLA

Todo o código deste repositório é distribuído sob a **GNU Affero General Public License v3.0 (AGPL-3.0-only)**.

### O que isso significa para você

- ✅ Você pode estudar, usar, modificar e redistribuir o código livremente.
- ✅ Empresas que desejam hospedar por conta própria podem usar o código dentro dos termos da AGPL v3.
- ✅ Derivações devem manter a mesma licença AGPL v3 e disponibilizar o código-fonte para usuários que interagem com o software por rede.
- ❌ Não é permitido distribuir versões modificadas do código sob licença proprietária fechada sem negociação comercial separada.

### Por que o CLA?

Todos os contribuidores devem assinar o **Contributor License Agreement (CLA)** antes que suas Pull Requests sejam aceitas. O CLA garante que:

- Os mantenedores possam vender hospedagem, suporte ou licenças comerciais usando o código enviado pela comunidade.
- Não haja ambiguidades legais sobre a titularidade das contribuições.
- O projeto possa continuar sendo oferecido sob AGPL v3 para a comunidade e sob licença comercial para empresas que precisam de isenção das obrigações de copartilhamento.

Leia o CLA completo em [`CLA.md`](CLA.md).

---

## Como Contribuir

### 1. Leia os documentos

Antes de começar, leia:
- [`CLA.md`](CLA.md) — o acordo de licença de contribuidor
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) — nosso código de conduta (se existir)
- [`docs/processo-correcoes.md`](docs/processo-correcoes.md) — os 6 portões de uma correção
- [`docs/standards/python.md`](docs/standards/python.md) — padrões de código Python
- [`docs/standards/cicd.md`](docs/standards/cicd.md) — gates de CI/CD
- [`docs/governanca/gestao-branches.md`](docs/governanca/gestao-branches.md) — trunk-based a partir de `main`

### 2. Crie um fork e uma branch

```bash
git clone https://github.com/nex2u-iagen/Batente-Harness.git
cd Batente-Harness
git checkout main && git pull
git checkout -b fix/meu-defeito   # ou feat/, docs/, hotfix/
```

> O projeto é **trunk-based**: toda branch nasce da `main` atualizada e volta para ela.
> Não existe branch de integração intermediária.

### 3. Siga os padrões de código

Todos os arquivos Python devem seguir o padrão definido em [`docs/standards/python.md`](docs/standards/python.md):

- Type hints em toda função pública
- Nomes de identificadores em português
- Docstrings em estilo Google para funções públicas
- `raise ... from exc`; nunca `except Exception: pass` sem log
- Nenhum `MagicMock` em código de produção

### 4. Execute os gates locais antes de enviar

```bash
uv run ruff check .
uv run ruff format --check <apps>/ scripts/ conftest.py manage.py
uv run python scripts/lint_ratchet.py
uv run python scripts/validate_traceability.py
uv run python manage.py makemigrations --check --dry-run
uv lock --check
uv run python -m pytest -q <arquivo do teste> <módulo vizinho>
```

> Correção precisa de **prova de falha**: o teste novo deve falhar na `main` antes da
> correção e passar depois. Anexe as duas saídas no PR.

### 5. Abra uma Pull Request

- Descreva claramente o que foi alterado e por quê.
- Referencie issues relacionadas.
- Certifique-se de que todos os testes do escopo estão verdes.
- Assine eletronicamente o CLA quando solicitado pelo bot de verificação.

---

## Regras de Branch Protection

A branch `main` é o tronco e só recebe merge por PR. Para fazer merge:

1. Todos os status checks do CI devem passar: `Ruff lint + format`,
   `Deploy (compose e imagem)` e `Testes pytest`.
2. O bot de verificação do CLA deve aprovar sua contribuição.
3. Pelo menos um mantenedor deve revisar e aprovar a Pull Request.
4. O PR deve estar atualizado com a `main` e sem force-push.

PRs vindos de fork exigem aprovação manual do workflow antes de rodar. Enquanto o run
estiver em `action_required`, não existe check verde — o mantenedor aprova o run e
revalida a correção localmente antes do merge.

---

## Perguntas Frequentes

**Preciso assinar o CLA para reportar um bug?**
Não. Relatar bugs via issues não requer assinatura do CLA. O CLA é necessário apenas para submissões de código (Pull Requests).

**Posso contribuir com documentação?**
Sim! Melhorias na documentação são bem-vindas e também requerem aceitação do CLA.

**E se eu quiser usar o código em um produto proprietário?**
A AGPL v3 não permite isso. Entre em contato com os mantenedores para negociar uma licença comercial separada.

**Quem detém os direitos autorais das minhas contribuições?**
Você detém os direitos autorais, mas concede ao Projeto uma licença irrevogável para usar, modificar e distribuir sua contribuição sob os termos do CLA.

---

**Última atualização:** 02 de dezembro de 2026  
**Contato:** nex2u-iagen