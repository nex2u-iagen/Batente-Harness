# Base Normativa — Harness Base PME

> Fonte única de verdade para referência normativa do projeto.
> Última verificação: 10/12/2026.

---

## Regras de uso

- **Nunca citar o PL 2338/2023 como norma vigente.** Ele é uma proposição em tramitação, sem eficácia vinculante.
- **Nunca citar a Lei nº 15.160/2025 junto ao PL 2338.**
  Essa norma existe, mas trata do Código Penal (atenuante etária e prescrição
  em crimes sexuais contra a mulher) — não tem relação com IA.
- Todos os documentos do projeto devem linkar para este arquivo em vez de repetir o conteúdo normativo.

---

## Normas aplicadas

| Norma | Status | Observações |
|-------|--------|-------------|
| LGPD — Lei 13.709/2018 | Em vigor | Base legal para proteção de dados pessoais |
| PL 2338/2023 | Em tramitação | Proposição aprovada no Senado (10/12/2024), na Câmara desde 17/03/2025. **Não é norma vigente.** Controles adotados por antecipação voluntária. |
| ISO/IEC 42001:2023 | Referência | Sistema de gestão de IA |

---

## PL 2338/2023 — Artigos (texto do Senado)

| Artigo | Conteúdo | Observação |
|--------|----------|------------|
| Art. 5º | Rol de direitos (informação, explicação, contestação, participação humana, não discriminação) | Direitos do titular perante sistemas de IA |
| Art. 7º | Dever de informação prévia | Informação sobre interação com sistema de IA |
| Art. 8º | Direito à explicação | Explicação sobre decisões automatizadas |
| Arts. 25–26 | Avaliação de Impacto (AIA) | Obrigação para sistemas de alto risco |
| Art. 14 | Alto risco | Classificação de sistemas de IA de alto risco |

> O substitutivo da Câmara pode renumerar estes artigos. Antes de publicar citações específicas, conferir a versão em tramitação na Câmara.

---

## Base legal LGPD para auditoria de IA

| Situação | Base legal | Justificativa |
|----------|-----------|---------------|
| Controle de custos, segurança, auditoria | Legítimo interesse (Art. 7º, IX) | Registro de decisões de IA é medida voluntária de governança, antecipando o PL 2338/2023 |
| Registro de decisões de IA | Legítimo interesse (Art. 7º, IX) | Não se apoia no Art. 7º, II (obrigação legal inexistente para PL não vigente) |

---

## Retenção de trilha de auditoria

| Classe | Prazo | Base |
|--------|-------|------|
| Dados operacionais (traces, custos) | Conforme `OBSERVABILIDADE_RETENCAO_TOTAL_DIAS` | Legítimo interesse (Art. 7º, IX) |
| Trilha de auditoria (trace_events, session_io) | Conforme `OBSERVABILIDADE_RETENCAO_COMPLETA_DIAS`, padrão 5 anos | Conservação para obrigação legal/regulatória (Art. 16, I, LGPD) |
