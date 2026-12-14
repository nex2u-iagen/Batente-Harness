# Governança de IA — Índice e Matriz de Responsabilidade

> Batente — Plataforma Multi-Tenant de Agentes IA No-Code  
> Versão: 0.2.0 · Data: 11/11/2026  
> Base normativa: LGPD (Lei 13.709/2018), PL 2338/2023 (proposição em tramitação — não vigente), ISO/IEC 42001:2023

## 1. Visão Geral

Este conjunto de documentos estabelece o **Sistema de Gestão de IA (SGIA)** do Batente, definindo políticas, controles, responsabilidades e procedimentos para o desenvolvimento, implantação e operação de agentes de IA no ambiente multi-tenant de PMEs.

| Documento | Descrição | Norma de referência |
|-----------|-----------|---------------------|
| `politica-ia.md` | Política oficial de IA — apresentada na instalação e referenciada pelos agentes | ISO 42001 (5.2) · PL 2338 Art. 5º |
| `../politica-ia-canvas-e-enforcement.md` | Canvas único de edição da política (UX leigo) + enforcement fail-closed em runtime | Implementação dos controles desta política |
| `escopo-sgia.md` | Escopo do Sistema de Gestão de IA (SGIA) | ISO 42001 (4.3) |
| `gestao-risco.md` | Gestão de risco da IA — identificação, avaliação, tratamento e monitoramento | ISO 42001 (6.1.2, 8.1) · PL 2338 Art. 14 |
| `lgpd.md` | Conformidade LGPD — direitos do titular, acesso, correção, eliminação, anonimização | LGPD 13.709/2018 |
| `pl2338.md` | Conformidade PL 2338/2023 — avaliação de impacto, classificação de risco, direito à explicação | PL 2338/2023 |
| `iso42001.md` | Implementação ISO/IEC 42001:2023 — controles do Anexo A e cláusulas | ISO/IEC 42001:2023 |

## 2. Princípios de Governança de IA

| Princípio | Descrição | Como é aplicado |
|-----------|-----------|-----------------|
| **Transparência** | Usuários são informados quando interagem com IA | Badge "Decisão IA" no chat; trace completo (prompt → reasoning → resposta) |
| **Explicabilidade** | Decisões da IA são rastreáveis e explicáveis | `AgentTraceEvent` captura raciocínio, entrada e saída do modelo |
| **Supervisão Humana** | Ações de alto risco requerem aprovação humana | Gates de aprovação no ReactLoop para tools mutáveis |
| **Segurança de Dados** | Isolamento de tenant e criptografia em trânsito | `multi_tenant` + TLS (HSTS, CSP) |
| **Rastreabilidade** | Cada decisão deixa trilha imutável | `AgentTraceEvent`, `ExecutionAuditRecord`, `ApprovalRecord` |
| **Não Discriminação** | Evals de viés detectam discriminação | `observabilidade/evals.py` |

## 3. Matriz RACI de Governança

| Atividade | DPO / Compliance | SGIA Owner | Tenant Admin | Usuário Final |
|-----------|------------------|------------|--------------|---------------|
| Política de IA | A | R | C | I |
| Classificação de risco do agente | C | R | A | I |
| Aprovação de tools mutáveis | I | C | A | R |
| Acesso/correção/eliminação (LGPD) | R | A | C | R |
| Retenção e anonimização | R | A | I | I |
| Auditoria e conformidade | A | R | C | I |

R = Responsável · A = Aprovador · C = Consultado · I = Informado

## 4. Como usar este conjunto

1. Comece por [`politica-ia.md`](politica-ia.md) — a política oficial apresentada na instalação.
2. Consulte [`escopo-sgia.md`](escopo-sgia.md) para entender os limites do SGIA.
3. Use [`gestao-risco.md`](gestao-risco.md) para classificar e tratar riscos de agentes.
4. Aplique [`lgpd.md`](lgpd.md) para atender direitos do titular e anonimização.
5. Aplique [`pl2338.md`](pl2338.md) para avaliação de impacto e direito à explicação.
6. Valide com [`iso42001.md`](iso42001.md) contra a norma ISO/IEC 42001:2023.

---

*Este índice é mantido pelo time de governança. Alterações no escopo ou nos controles devem ser refletidas aqui e nos documentos vinculados.*