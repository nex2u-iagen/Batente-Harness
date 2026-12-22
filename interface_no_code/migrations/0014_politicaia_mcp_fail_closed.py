# TRACE: politica-ia | Política de IA: conectores MCP customizados e backfill fail-closed. | sha256:pendente
"""Adiciona o opt-in de conectores MCP customizados e faz backfill do legado.

Antes, ``verificar_mcp`` tratava listas vazias de presets/categorias como
"sem restrição". A semântica passa a ser fail-closed (vazio bloqueia tudo),
alinhada ao ``help_text`` dos campos e à Política de IA. Para não derrubar
políticas ativas que já autorizavam MCPs instalados, o backfill materializa
explicitamente os presets/categorias das conexões ativas do tenant e liga o
opt-in de conectores customizados (sem preset de origem) quando havia um
conector ativo nessa condição.

Políticas ativas sem conexões MCP instaladas continuam com listas vazias
(nada a preservar, fail-closed). Rascunhos não são tocados.
"""

from __future__ import annotations

from django.db import migrations, models


def _csv_lista(valor: str) -> list[str]:
    return [item.strip() for item in (valor or "").split(",") if item.strip()]


def _csv_uniao(atual: str, novos: list[str]) -> str:
    vistos = _csv_lista(atual)
    for item in novos:
        if item and item not in vistos:
            vistos.append(item)
    return ",".join(vistos)


def _backfill_mcp_fail_closed(apps, schema_editor):
    PoliticaIA = apps.get_model("interface_no_code", "PoliticaIA")
    McpPreset = apps.get_model("mcp_hub", "McpPreset")
    McpServerConnector = apps.get_model("mcp_hub", "McpServerConnector")

    politicas = PoliticaIA.objects.filter(ativo=True, mcp_habilitado=True)
    for politica in politicas.iterator():
        if politica.tenant_id is None:
            continue
        presets_atuais = _csv_lista(politica.mcp_presets_permitidos)
        categorias_atuais = _csv_lista(politica.mcp_categorias_permitidas)
        presets_originais = list(presets_atuais)

        conectores = McpServerConnector.objects.filter(tenant_id=politica.tenant_id, is_active=True)
        tem_customizado = conectores.filter(preset_origin__isnull=True).exists()

        alterou = False
        if not presets_atuais:
            preset_ids = [
                str(preset_id)
                for preset_id in conectores.exclude(preset_origin__isnull=True)
                .values_list("preset_origin_id", flat=True)
                .distinct()
            ]
            if preset_ids:
                politica.mcp_presets_permitidos = ",".join(preset_ids)
                presets_atuais = preset_ids
                alterou = True
            # Comportamento anterior: com a lista de presets vazia, o conector
            # customizado era aceito; com lista preenchida, era barrado. Só
            # preserva o opt-in no primeiro caso.
            if not presets_originais and tem_customizado:
                politica.mcp_conectores_customizados_permitidos = True
                alterou = True

        if not categorias_atuais:
            categorias: list[str] = []
            if presets_atuais:
                categorias = list(
                    McpPreset.objects.filter(id__in=presets_atuais)
                    .exclude(categoria="")
                    .values_list("categoria", flat=True)
                    .distinct()
                )
            if politica.mcp_conectores_customizados_permitidos:
                categorias.append("outros")
            if categorias:
                politica.mcp_categorias_permitidas = ",".join(dict.fromkeys(categorias))
                alterou = True
        elif politica.mcp_conectores_customizados_permitidos:
            novo = _csv_uniao(politica.mcp_categorias_permitidas, ["outros"])
            if novo != politica.mcp_categorias_permitidas:
                politica.mcp_categorias_permitidas = novo
                alterou = True

        if alterou:
            politica.save(
                update_fields=[
                    "mcp_presets_permitidos",
                    "mcp_categorias_permitidas",
                    "mcp_conectores_customizados_permitidos",
                ]
            )


class Migration(migrations.Migration):
    dependencies = [
        ("interface_no_code", "0013_politicaia_sync_pendente"),
        ("mcp_hub", "0011_oauth_nativo_nubank"),
    ]

    operations = [
        migrations.AddField(
            model_name="politicaia",
            name="mcp_conectores_customizados_permitidos",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Permitir conectores MCP sem preset de origem (SSE/Streamable HTTP "
                    "configurados manualmente). Exige também a categoria 'outros' nas "
                    "categorias permitidas. Desligado por padrão (fail-closed)."
                ),
                verbose_name="Conectores MCP customizados permitidos",
            ),
        ),
        migrations.RunPython(_backfill_mcp_fail_closed, migrations.RunPython.noop),
    ]
