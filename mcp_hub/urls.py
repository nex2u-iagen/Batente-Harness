# TRACE: 008-alta-coesao-baixo-acoplamento | URLs do MCP Hub. | sha256:b6829d60
"""URLs do MCP Hub."""

from django.urls import path

from mcp_hub import views, views_oauth

app_name = "mcp_hub"

urlpatterns = [
    path("", views.mcp_lista, name="mcp_lista"),
    path("ajuda/", views.mcp_ajuda, name="mcp_ajuda"),
    path("novo/", views.mcp_form, name="mcp_novo"),
    path("oauth/callback/", views_oauth.mcp_oauth_callback, name="mcp_oauth_callback"),
    path(
        "presets/<uuid:preset_id>/oauth/iniciar/",
        views_oauth.mcp_oauth_iniciar,
        name="mcp_oauth_iniciar",
    ),
    path(
        "<uuid:connector_id>/oauth/reconectar/",
        views_oauth.mcp_oauth_reconectar,
        name="mcp_oauth_reconectar",
    ),
    path("<uuid:mcp_id>/editar/", views.mcp_form, name="mcp_editar"),
    path("<uuid:connector_id>/", views.mcp_detalhe, name="mcp_detalhe"),
    path("<uuid:connector_id>/toggle/", views.mcp_toggle, name="mcp_toggle"),
    path("<uuid:connector_id>/desinstalar/", views.mcp_desinstalar, name="mcp_desinstalar"),
    path("<uuid:connector_id>/testar/", views.mcp_testar_conexao, name="mcp_testar"),
    path("<uuid:connector_id>/rotacionar/", views.mcp_rotacionar_credencial, name="mcp_rotacionar"),
    path(
        "presets/<uuid:preset_id>/instalar/", views.mcp_instalar_preset, name="mcp_instalar_preset"
    ),
    path("presets/<uuid:preset_id>/ativar/", views.mcp_ativar_preset, name="mcp_ativar_preset"),
    path("testar-preview/", views.mcp_testar_preview, name="mcp_testar_preview"),
]
