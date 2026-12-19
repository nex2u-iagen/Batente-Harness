# TRACE: 008-alta-coesao-baixo-acoplamento | Seed 60+ presets | sha256:5d2ec6fc
"""Seed command para popular presets MCP para PMEs.

Cria presets pre-configurados dos MCPs mais populares para empresas brasileiras.
Rodar: python manage.py seed_mcp_presets
"""

from django.core.management.base import BaseCommand

from mcp_hub.models import McpPreset, McpServerConnector
from mcp_hub.presets import PRESETS


class Command(BaseCommand):
    help = (
        "Cria presets MCP para PMEs (Google Workspace Oficiais, Outlook, Asaas, RD Station, etc.)"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--preinstall",
            action="store_true",
            help="Cria McpServerConnector para todos os presets no departamento Demo",
        )
        parser.add_argument(
            "--install-base",
            action="store_true",
            help="Instala presets marcados como is_system_base para todos os tenants ativos",
        )

    def handle(self, *args, **options):
        criados = 0
        atualizados = 0
        nomes_validos = {p["nome"] for p in PRESETS}
        for preset_data in PRESETS:
            obj, created = McpPreset.objects.update_or_create(
                nome=preset_data["nome"],
                defaults=preset_data,
            )
            if created:
                criados += 1
                self.stdout.write(f"  [OK] Criado: {obj}")
            else:
                atualizados += 1
                self.stdout.write(f"  [~] Atualizado: {obj}")

        desativados = (
            McpPreset.objects.filter(is_active=True)
            .exclude(nome__in=nomes_validos)
            .update(is_active=False)
        )
        if desativados:
            self.stdout.write(f"  [-] Desativados {desativados} presets obsoletos")

        self.stdout.write(
            self.style.SUCCESS(
                f"\nPresets MCP: {criados} criados, {atualizados} atualizados, "
                f"{desativados} desativados (total ativo: {McpPreset.objects.filter(is_active=True).count()})"
            )
        )

        if options["preinstall"]:
            self._preinstall_connectors()

        if options["install_base"]:
            self._install_system_base()

    def _preinstall_connectors(self):
        """Cria McpServerConnector para todos os presets no departamento Demo."""
        from multi_tenant.models import Department, Tenant

        try:
            tenant = Tenant.objects.get(name="Empresa Demo")
        except Tenant.DoesNotExist:
            self.stdout.write(
                self.style.WARNING("  Tenant 'Empresa Demo' nao encontrado. Pulando pre-install.")
            )
            return

        depto, _ = Department.objects.get_or_create(
            tenant=tenant, name="Demo", defaults={"description": "Departamento Demo"}
        )

        # OAuth nativo exige autorizacao no provedor: nao pode ser pre-instalado
        # sem credencial (o conector nasceria inutil e sem token no Vault).
        presets = McpPreset.objects.filter(is_active=True, oauth_nativo=False)
        criados = 0
        for preset in presets:
            exists = McpServerConnector.objects.filter(department=depto, name=preset.nome).exists()
            if not exists:
                McpServerConnector.objects.create(
                    tenant=tenant,
                    department=depto,
                    name=preset.nome,
                    transport_type=preset.transport_type,
                    command=preset.command,
                    args=preset.args,
                    endpoint_url=preset.endpoint_url,
                    preset_origin=preset,
                    is_active=True,
                    health_status="pending",
                )
                criados += 1
                self.stdout.write(f"  [PRE-INSTALL] {preset.nome}")

        self.stdout.write(
            self.style.SUCCESS(
                f"\nPre-install: {criados} conectores criados no departamento Demo "
                f"(total: {McpServerConnector.objects.filter(department=depto).count()})"
            )
        )

    def _install_system_base(self):
        """Instala presets is_system_base para todos os tenants ativos."""
        from multi_tenant.models import Department, Tenant

        tenants = Tenant.objects.filter(active_plan_status="ACTIVE")
        if not tenants.exists():
            self.stdout.write(self.style.WARNING("  Nenhum tenant ativo encontrado."))
            return

        system_presets = McpPreset.objects.filter(is_active=True, is_system_base=True)
        if not system_presets.exists():
            self.stdout.write(self.style.WARNING("  Nenhum preset system_base encontrado."))
            return

        total_instalados = 0
        for tenant in tenants:
            depto, _ = Department.objects.get_or_create(
                tenant=tenant,
                name="Geral",
                defaults={"description": "Departamento geral do tenant"},
            )
            for preset in system_presets:
                exists = McpServerConnector.objects.filter(
                    department=depto, preset_origin=preset
                ).exists()
                if not exists:
                    McpServerConnector.objects.create(
                        tenant=tenant,
                        department=depto,
                        name=preset.nome,
                        transport_type=preset.transport_type,
                        command=preset.command,
                        args=preset.args,
                        endpoint_url=preset.endpoint_url,
                        preset_origin=preset,
                        is_active=True,
                        health_status="unknown",
                    )
                    total_instalados += 1
                    self.stdout.write(f"  [BASE] {preset.nome} -> {tenant.name}")

        self.stdout.write(
            self.style.SUCCESS(
                f"\nSystem base: {total_instalados} conectores instalados em "
                f"{tenants.count()} tenants"
            )
        )
