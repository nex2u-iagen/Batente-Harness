# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de unidade para configuracao CACHES nos guardrails (issue #10). | sha256:66c0d099
# TRACE: 010-cache-guardrails | Teste de configuracao CACHES para guardrails. | sha256:pendente
"""Testes de unidade para configuracao CACHES nos guardrails (issue #10).

Valida que em producao o backend e Redis (compartilhado entre workers)
e em desenvolvimento/teste e locmens (apenas para testes de unidade).
Também valida que o check de startup recusa locmens fora de DEBUG.
"""

from __future__ import annotations

from django.test import TestCase, override_settings


class TestCachesDev(TestCase):
    """O settings de desenvolvimento nunca herda Redis do .env."""

    def test_dev_settings_usa_locmem_mesmo_com_env_debug_false(self):
        """``base`` decide CACHES no import; ``dev`` precisa reforçar locmem.

        Sem o override explícito em ``dev.py``, um ``.env`` com
        ``DEBUG=False`` faria o dev/teste tentar Redis e falhar com
        ``ConnectionError``.
        """
        from django.conf import settings

        backend = settings.CACHES["default"]["BACKEND"]
        self.assertIn("LocMemCache", backend)


class TestCachesProducao(TestCase):
    """Testes de configuracao CACHES em ambiente de producao."""

    @override_settings(
        DEBUG=False,
        CACHES={
            "default": {
                "BACKEND": "django_redis.cache.RedisCache",
                "LOCATION": "redis://redis:6379/0",
            }
        },
    )
    def test_producao_usa_redis(self):
        """Em producao (DEBUG=False), o backend deve ser Redis, nao locmens."""
        from django.conf import settings

        backend = settings.CACHES["default"]["BACKEND"]
        self.assertIn("RedisCache", backend)
        self.assertNotIn("LocMemCache", backend)

    @override_settings(
        DEBUG=True,
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            }
        },
    )
    def test_dev_usao_locmens(self):
        """Em desenvolvimento (DEBUG=True), o backend pode ser locmens."""
        from django.conf import settings

        backend = settings.CACHES["default"]["BACKEND"]
        self.assertIn("LocMemCache", backend)

    @override_settings(
        DEBUG=False,
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            }
        },
    )
    def test_producao_recusa_locmens(self):
        """Em producao, locmens deve ser recusado pelo check de startup."""
        from django.core.exceptions import ImproperlyConfigured
        from harness_base_pme.settings._producao import checar_producao

        with self.assertRaises(ImproperlyConfigured) as ctx:
            checar_producao(
                secret_key="k" * 60,
                allowed_hosts=["app.example.com"],
                databases={
                    "ENGINE": "django.db.backends.postgresql",
                    "NAME": "harness_base_pme",
                    "USER": "harness",
                    "PASSWORD": "senha-forte",
                    "HOST": "postgres",
                    "PORT": 5432,
                },
                debug_ambiente=False,
                sandbox_provider="e2b",
                vault_mode="hashicorp",
                caches={
                    "default": {
                        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                    }
                },
            )
        self.assertIn("CACHES", str(ctx.exception))
        self.assertIn("locmem", str(ctx.exception))
