# MCP Nubank Oficial (OAuth 2.1 nativo)

> Status: ativo · Preset `Nubank (Oficial)` no MCP Hub.
> Endpoint oficial: `https://mcp.nubank.com.br/mcp`.

## O que é

O Batente disponibiliza o conector oficial do Nubank como um preset nativo do
MCP Hub. Diferente de um MCP com API key manual, a conexão usa OAuth 2.1 com
descoberta automática, cadastro dinâmico de cliente (DCR) e PKCE S256. A
autorização e a escolha de permissões acontecem no app do Nubank.

## Fluxo

1. O supervisor abre **MCP Hub → Nubank (Oficial) → Conectar**.
2. O Batente descobre os metadados do provedor:
   - `/.well-known/oauth-protected-resource` (RFC 9728);
   - `/.well-known/oauth-authorization-server` (RFC 8414).
3. O Batente registra um cliente público no endpoint DCR do Nubank
   (`https://mcp.nubank.com.br/register`) com `token_endpoint_auth_method=none`.
4. O navegador é redirecionado para `https://mcp.nubank.com.br/authorize` com
   `state`, PKCE S256 e o escopo mínimo `agent:read`.
5. O usuário revisa as permissões no app do Nubank e autoriza o agente Batente.
6. O Nubank retorna ao callback do Batente em `/mcp/oauth/callback/`.
7. O Batente valida `state`, `iss` (RFC 9207), troca o `code` por token no
   backend e guarda o token no Vault. O conector é criado/atualizado já ativo.

## Escopos

O preset solicita apenas `agent:read` por padrão. Os escopos
`agent:write:payment` e `agent:admin` existem no provedor, mas **não** são
pedidos automaticamente: pagamentos e administração exigem decisão explícita
do usuário no app do Nubank.

## Segurança

- O Batente nunca pede PIN, senha, token ou código do Nubank no chat ou na UI.
- Nenhuma consulta financeira e nenhum Pix são feitos como teste de conexão.
  O botão **Testar Conexão** apenas lista as ferramentas disponíveis.
- O `state` é de uso único, guardado na sessão e validado no retorno.
- O `iss` do retorno é comparado com o emissor descoberto; divergência é
  recusada.
- Tokens ficam no Vault; o `api_key_vault_ref` do conector guarda apenas as
  referências.
- O fluxo usa `permissoes.filtro_saida.requisicao_egress` em todas as chamadas
  HTTP (anti-SSRF).
- A reconexão revoga as referências antigas do Vault em modo best-effort.

## Expiração e reconexão

O Nubank anuncia apenas `authorization_code` no `grant_types_supported`; não
há refresh token. Quando o token expira ou é revogado no app:

1. Abra o conector em **MCP Hub → Nubank (Oficial)**.
2. Clique em **Reconectar**.
3. Autorize novamente no app do Nubank.

O Batente marca o conector com `health_status=unknown` após a reconexão e não
tenta refresh no endpoint do Google (o provider `native` é gravado junto às
credenciais).

## Desenvolvimento local

- O redirect padrão em dev é `http://localhost:8000/mcp/oauth/callback/`.
- HTTP só é aceito em loopback (`localhost`, `127.0.0.1`, `::1`), conforme
  RFC 8252. Em produção use HTTPS.
- O `redirect_uri` é registrado dinamicamente no DCR; não é necessário
  cadastrar manualmente no Nubank.
- O usuário precisa estar logado como supervisor do departamento durante o
  retorno do provedor.

## Testes

```bash
DATABASE_URL='postgresql://harness:<senha>@127.0.0.1:5433/harness_base_pme' \
  uv run python -m pytest mcp_hub/tests/test_oauth_nativo.py -q
```

Cobrem: preset oficial, descoberta RFC 9728/8414, DCR, PKCE S256, URL de
autorização, troca de token, validação de `state`/`iss`, isolamento por
departamento, replay de callback, reconexão, revogação de referências antigas
e bloqueio de refresh indevido.

## Diagnóstico

| Sintoma | Causa provável | Ação |
|---------|----------------|------|
| `access_denied` | Autorização cancelada no app | Iniciar novamente |
| `invalid_grant` | Code expirado ou reutilizado | Iniciar novamente |
| `invalid_client` | DCR recusado | Verificar endpoint/registro e tentar de novo |
| 401/403 ao testar | Token expirado/revogado | Usar **Reconectar** |
| Callback inválido | Sessão expirada ou outro departamento | Iniciar novamente no departamento correto |

## Arquivos principais

- `mcp_hub/presets/financeiro.py` — definição do preset.
- `mcp_hub/services/oauth_nativo.py` — descoberta, DCR, PKCE e token.
- `mcp_hub/views_oauth.py` — iniciar, callback e reconectar.
- `mcp_hub/services/credentials.py` — persistência no Vault e provider nativo.
- `mcp_hub/templates/mcp_hub/mcp_ativar.html` — instruções de conexão.
- `mcp_hub/templates/mcp_hub/mcp_detalhe.html` — reconexão e aviso de OAuth.
- `mcp_hub/migrations/0011_oauth_nativo_nubank.py` — campo e preset.
- `mcp_hub/tests/test_oauth_nativo.py` — testes do fluxo.
