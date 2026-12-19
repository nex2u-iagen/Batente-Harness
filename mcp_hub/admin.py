# TRACE: 008-alta-coesao-baixo-acoplamento | Admin do MCP Hub. | sha256:1367afae
"""Admin do MCP Hub."""

from django.contrib import admin

from mcp_hub.models import McpActivationLog, McpPreset, McpServerConnector


@admin.register(McpPreset)
class McpPresetAdmin(admin.ModelAdmin):
    list_display = (
        "nome",
        "categoria",
        "transport_type",
        "requires_api_key",
        "oauth_nativo",
        "is_active",
    )
    list_filter = (
        "categoria",
        "transport_type",
        "requires_api_key",
        "oauth_nativo",
        "is_active",
    )
    search_fields = ("nome", "descricao")


@admin.register(McpServerConnector)
class McpServerConnectorAdmin(admin.ModelAdmin):
    list_display = ("name", "department", "transport_type", "health_status", "is_active")
    list_filter = ("transport_type", "health_status", "is_active")
    search_fields = ("name",)


@admin.register(McpActivationLog)
class McpActivationLogAdmin(admin.ModelAdmin):
    list_display = ("id", "employee", "preset", "metodo", "created_at")
    list_filter = ("metodo", "created_at")
    search_fields = ("preset__nome", "message_text")
    readonly_fields = ("employee", "preset", "connector_id", "metodo", "message_text", "created_at")
