# Reversa

> Framework de Engenharia Reversa instalado neste projeto.

## Como usar

Use o fluxo adequado no chat:

- `/reversa` — descobrir e documentar um sistema existente
- `/reversa-new` — criar PRD e specs para um projeto novo
- `/reversa-forward` — implementar ou evoluir código a partir das specs
- `/reversa-migrate` — planejar a migração de um sistema legado
- `/reversa-docs` — gerar o mini-site visual da documentação
- `/reversa-agents-help` — consultar o catálogo completo de agentes

## Comportamento ao ativar

Quando o usuário digitar `/reversa` ou a palavra `reversa` sozinha em uma mensagem:

1. Ative o skill `reversa` disponível em `.agents/skills/reversa/SKILL.md`
2. Leia o SKILL.md na íntegra e siga exatamente as instruções do Reversa

> Skills do Reversa vivem **apenas** em `.agents/skills/` (a cópia em `.claude/skills/` foi removida para evitar duplicidade).

## Regra não-negociável

Nunca apague, modifique ou sobrescreva arquivos pré-existentes do projeto legado.
O Reversa escreve apenas em `.reversa/`, `_reversa_sdd/`, `_reversa_docs/` e `_reversa_forward/`.

## Arquitetura

### App `skills/`

Domínio de skills reutilizáveis — extraída de `interface_no_code/` em 2026-08-21.

- **Models**: `Skill`, `AgentSkill`, `SkillVersion`, `SkillAuditEvent`
- **Business logic**: `business.py` (hierarquia empresa→depto→agente, merge, compilação, persistência)
- **Views**: `views.py` (10 views CRUD)
- **URLs**: `skills/` (namespace `skills`)
- **Templates**: `skills/templates/skills/`
- **Tests**: `skills/tests/test_skills.py` (21 testes)

Imports de referência:
- `skills.models` — modelos
- `skills.business` — `compilar_skills()`, `persistir_compilacao()`, `skills_do_agente()`
- `skills.views` — views CRUD
- URLs: `skills:skill_lista`, `skills:skill_detalhe` (tags de template Django, como a tag de URL, não executadas pelo Jekyll)


## Política de edição do legado (Reversa)

Antes de criar, modificar ou apagar qualquer arquivo fora das pastas próprias do Reversa, leia `.reversa/reversa-config.json` e obedeça ao resultado:

- Arquivo ausente, JSON inválido ou campo com tipo errado: trate como `allowLegacyEdits: false` (falha segura, nenhuma escrita fora das pastas do Reversa).
- `allowLegacyEdits: false`: recuse a escrita, informando o caminho recusado, o estado atual da config e o que o usuário deve editar para liberar.
- `allowLegacyEdits: true` com `allowedPaths` não vazio: escreva apenas em caminhos que casem com algum glob da lista (globs relativos à raiz do projeto, com `/`, suportando `*` e `**`).
- `allowLegacyEdits: true` com `allowedPaths` vazio ou ausente: projeto liberado; avise uma vez por sessão que a liberação é irrestrita.

Nunca crie nem edite `.reversa/reversa-config.json` por iniciativa própria: pedido na conversa não é liberação implícita, alterações nesse arquivo são ato exclusivo do usuário.


# harness-pme — Pasta de criação de slides (Mira)

Esta pasta é uma instalação do **Mira**: agentes e templates para criar apresentações HTML animadas com D3.js. Trate Eli pelo nome e interaja em pt-br.

## Regras para o agente

1. **Fontes vinculadas**: o conteúdo das apresentações vem das fontes listadas em `mira.config.json` (`sources[]`). Leia das fontes, mas NUNCA crie, edite ou apague arquivos dentro delas. Todo output vai para `decks/`.
2. **Pipeline**: para criar slides, siga a ordem: `/mira-extract` → `/mira-planner` → `/mira-copywriter` → `/mira-builder` + `/mira-animator` → `/mira-validator`.
3. **Regra zero de animação**: toda animação ENTRA com coreografia e DEPOIS continua em loop interno perpétuo. Animação estática é proibida.
4. **Tema**: o tema padrão deste projeto é `mira-dark`. Use SEMPRE as CSS variables do tema (`var(--mira-primary)` etc.) — nunca cores hardcoded. Temas em `mira-templates/themes/`.
5. **Idioma**: siga `_shared/idioma.md` — todo texto visível em português brasileiro com acentuação 100% correta.
6. **Templates**: blueprints de slides em `mira-templates/slides/`, decks completos em `mira-templates/decks/`, cards atômicos em `mira-builder/templates/` (dentro das skills).
7. **Offline / firewall**: por padrão o deck carrega libs por CDN (Tailwind, AOS, Lucide, D3, fonte Inter). Se o usuário disser que o slide é bloqueado pelo firewall da empresa ou precisa rodar sem internet, use `/mira-offline` para deixar o deck self-contained (libs locais em `assets/vendor/`, abre por `file://`).

## Início da sessão

Um hook `SessionStart` já roda `node .mira/bin/version-notice.js` automaticamente. Se aparecer uma linha `[MIRA] Atualização disponível...` no contexto, siga a instrução dela: avise o usuário em uma linha e pergunte se ele quer que você atualize com `npx mira-animator update`. Só atualize se ele confirmar. (Se o hook estiver desligado, rode o script você mesmo no primeiro turno.)

## Estrutura de cada deck

A raiz contém somente o HTML final, launchers aplicáveis, `roteiro.md` nos decks de gravação e a pasta obrigatória `references/`. Arquivos de apoio ficam em `mira/`; imagens, fontes e bibliotecas ficam em `assets/`.

## Estrutura

```
mira.config.json     fontes vinculadas, tema padrão, decks criados
decks/               apresentações geradas (uma pasta por deck)
mira-templates/      themes, slides e decks de referência
.mira/               estado da instalação (não editar manualmente)
```
