# TRACE: 008-alta-coesao-baixo-acoplamento | Seed automático de presets MCP no setup. | sha256:pendente
"""Insere automaticamente os presets MCP globais do Batente no banco.

Executa em toda aplicacao de migrations (docker compose up -> migrate),
garantindo que a biblioteca de MCPs ja esteja disponivel para o admin do
tenant logo apos o setup, sem necessidade de comando manual.
"""

from __future__ import annotations

from django.db import migrations


def seed_presets_mcp(apps, schema_editor):
    """Cria (ou atualiza) todos os presets MCP globais do Batente."""
    McpPreset = apps.get_model("mcp_hub", "McpPreset")

    from mcp_hub.presets import PRESETS

    campos_historicos = {campo.name for campo in McpPreset._meta.get_fields()}
    for preset_data in PRESETS:
        nome = preset_data["nome"]
        # A migration usa o modelo histórico: ignora chaves adicionadas depois
        # (ex.: oauth_nativo) para continuar aplicável em bancos novos.
        defaults = {k: v for k, v in preset_data.items() if k != "nome" and k in campos_historicos}
        McpPreset.objects.update_or_create(nome=nome, defaults=defaults)


def remover_presets_mcp(apps, schema_editor):
    """Remove os presets MCP inseridos por esta migration (reversao)."""
    McpPreset = apps.get_model("mcp_hub", "McpPreset")
    McpPreset.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("mcp_hub", "0008_remove_mcpserverconnector_latencia_media_ms_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_presets_mcp, remover_presets_mcp),
    ]
