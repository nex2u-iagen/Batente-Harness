# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do IP usado na chave do throttle (issue #17: bypass via XFF). | sha256:320b7986
# TRACE: 008-alta-coesao-baixo-acoplamento | Testes do IP usado na chave do throttle (issue #17: bypass via XFF). | sha256:pendente
"""Testes do IP usado na chave do throttle (issue #17: bypass via XFF)."""

from __future__ import annotations

from django.test import SimpleTestCase, override_settings

from permissoes.throttle import ip_do_request


def _request(meta: dict):
    """Stub mínimo de ``HttpRequest``: o helper só lê ``META``."""

    class R:
        META = meta

    return R()


class TestIpDoRequest(SimpleTestCase):
    def test_sem_xff_usa_remote_addr(self):
        r = _request({"REMOTE_ADDR": "10.0.0.7"})
        assert ip_do_request(r) == "10.0.0.7"

    def test_xff_forjado_sem_proxy_confiavel_e_ignorado(self):
        """#17: cliente forja XFF a cada tentativa — throttle segue no IP real."""
        r = _request({"REMOTE_ADDR": "203.0.113.9", "HTTP_X_FORWARDED_FOR": "1.2.3.4"})
        assert ip_do_request(r) == "203.0.113.9"

    @override_settings(THROTTLE_PROXY_IPS=["10.0.0.254"])
    def test_xff_aceito_com_proxy_confiavel(self):
        r = _request(
            {
                "REMOTE_ADDR": "10.0.0.254",
                "HTTP_X_FORWARDED_FOR": "1.2.3.4, 5.6.7.8",
            }
        )
        # O hop mais confiável é o último anexado pelo proxy visível.
        assert ip_do_request(r) == "5.6.7.8"

    @override_settings(THROTTLE_PROXY_IPS=["10.0.0.254", "10.0.0.253"])
    def test_cadeia_de_proxies_confiaveis_descarta_hops(self):
        r = _request(
            {
                "REMOTE_ADDR": "10.0.0.254",
                "HTTP_X_FORWARDED_FOR": "1.2.3.4, 10.0.0.253",
            }
        )
        assert ip_do_request(r) == "1.2.3.4"

    @override_settings(THROTTLE_PROXY_IPS=["10.0.0.254"])
    def test_xff_todo_de_proxies_confiaveis_cai_no_remoto(self):
        r = _request(
            {
                "REMOTE_ADDR": "10.0.0.254",
                "HTTP_X_FORWARDED_FOR": "10.0.0.254",
            }
        )
        assert ip_do_request(r) == "10.0.0.254"

    @override_settings(THROTTLE_PROXY_IPS=["10.0.0.254"])
    def test_proxy_remoto_fora_da_lista_ignora_xff(self):
        """Par do teste acima: só o proxy declarado pode falar pelo cliente."""
        r = _request(
            {
                "REMOTE_ADDR": "10.0.0.99",
                "HTTP_X_FORWARDED_FOR": "5.6.7.8",
            }
        )
        assert ip_do_request(r) == "10.0.0.99"
