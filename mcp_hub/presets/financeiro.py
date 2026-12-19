# TRACE: 008-alta-coesao-baixo-acoplamento | 5 presets Financeiro | sha256:0e105b91
"""Presets MCP: Financeiro (Community + Microsoft + Nubank oficial)."""

from .base import _api_key_field

PRESETS = [
    # === Financeiro ===
    {
        "nome": "Asaas",
        "descricao": "Cobrancas, PIX, boletos, assinaturas e NF-e",
        "categoria": "financeiro",
        "icon": "💰",
        "transport_type": "SSE",
        "endpoint_url": "https://api.mcp.ai/p_asaas",
        "requires_api_key": True,
        "api_key_env_var": "ASAAS_API_KEY",
        "config_fields": _api_key_field(
            "Chave da API Asaas",
            "Acesse https://api.asaas.com, faca login e copie sua chave de API (Producao ou Homologacao).",
            "https://api.asaas.com",
            "ASAAS_API_KEY",
        ),
    },
    {
        "nome": "Stripe",
        "descricao": "Pagamentos recorrentes e checkout Stripe",
        "categoria": "financeiro",
        "icon": "💳",
        "transport_type": "SSE",
        "endpoint_url": "https://mcp.stripe.com/",
        "requires_api_key": True,
        "api_key_env_var": "STRIPE_API_KEY",
        "config_fields": _api_key_field(
            "Chave secreta Stripe (sk_live_ ou sk_test_)",
            "Copie a chave secreta do painel de chaves da API Stripe.",
            "https://dashboard.stripe.com/apikeys",
            "STRIPE_API_KEY",
        ),
    },
    {
        "nome": "PayPal",
        "descricao": "Pagamentos e cobrancas PayPal",
        "categoria": "financeiro",
        "icon": "🅿️",
        "transport_type": "SSE",
        "endpoint_url": "https://mcp.paypal.com/sse",
        "requires_api_key": True,
        "api_key_env_var": "PAYPAL_API_KEY",
        "config_fields": _api_key_field(
            "Client Secret PayPal",
            "Crie um app no PayPal Developer e copie o Client Secret.",
            "https://developer.paypal.com/dashboard/applications",
            "PAYPAL_API_KEY",
        ),
    },
    {
        "nome": "Square",
        "descricao": "Pagamentos e gestao de negcios Square",
        "categoria": "financeiro",
        "icon": "⬛",
        "transport_type": "SSE",
        "endpoint_url": "https://mcp.squareup.com/sse",
        "requires_api_key": True,
        "api_key_env_var": "SQUARE_ACCESS_TOKEN",
        "config_fields": _api_key_field(
            "Token de Acesso Square",
            "Acesse https://developer.squareup.com/apps, crie um app e gere um token de acesso.",
            "https://developer.squareup.com/apps",
            "SQUARE_ACCESS_TOKEN",
        ),
    },
    {
        "nome": "Nubank (Oficial)",
        "descricao": (
            "Conector oficial do Nubank para agentes via MCP. A autorizacao e as "
            "permissoes sao definidas no app do Nubank, com retorno automatico ao Batente."
        ),
        "categoria": "financeiro",
        "icon": "💜",
        "transport_type": "STREAMABLE_HTTP",
        "endpoint_url": "https://mcp.nubank.com.br/mcp",
        "requires_api_key": False,
        "api_key_env_var": "",
        "config_fields": [],
        "oauth_nativo": True,
    },
]
