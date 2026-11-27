# Política de Segurança

## Versões suportadas

Este projeto está em fase de **piloto público**. Correções de segurança serão avaliadas caso a caso na branch ativa e na próxima tag de release.

| Versão | Suporte |
|--------|---------|
| `0.2.x` (piloto atual) | Correções de segurança prioritárias |
| < `0.2.0` | Não suportado |

## Como reportar uma vulnerabilidade

**Não abra issue pública para vulnerabilidades de segurança.**

Reporte de forma privada para os mantenedores do repositório:

1. Use o canal privado de segurança do GitHub (Security Advisories), se habilitado no repositório.
2. Se o canal privado não estiver disponível, contate os mantenedores pelo canal oficial informado no README/release e inclua `[SECURITY]` no assunto.

Inclua, quando possível:

- Descrição do problema e impacto
- Passos para reproduzir (PoC seguro)
- Versão/commit afetado
- Configuração relevante (dev/full/prod), sem segredos
- Sugestão de mitigação, se houver

## O que esperar

- Confirmação de recebimento em até 5 dias úteis (melhor esforço no piloto).
- Avaliação de severidade e plano de correção/mitigação.
- Divulgação coordenada após correção, quando aplicável.

## Escopo

Exemplos em escopo:

- Autenticação, autorização, isolamento multi-tenant
- Exposição de segredos/chaves BYOK/vault
- Execução de código, sandbox escape, injeção de prompt/comando
- Vazamento de dados entre tenants/sessões
- Falhas em gates de aprovação, auditoria ou compliance

Fora de escopo típico:

- Vulnerabilidades em dependências sem impacto demonstrável no projeto
- Configuração insegura feita pelo operador (ex.: `DEBUG=True`, senha fraca, porta exposta) quando o projeto já documenta/guardrail
- Ataques de engenharia social

## Boas práticas para operadores

- Use perfil de produção com `DEBUG=False`, `DJANGO_SECRET_KEY` forte, `ALLOWED_HOSTS` explícito.
- Não exponha Postgres/Redis/EpochDB/Phoenix publicamente; só o `app` deve publicar porta.
- Use `VAULT_MODE` adequado e `SANDBOX_PROVIDER` efêmero seguro (não `docker`) em produção.
- Não use credenciais de demo (`demo/admin123`) fora de ambiente local de desenvolvimento.
- Mantenha backups e teste restore conforme `docs/operacao.md`.
