"""Testes do IP usado na chave do throttle (issue #17: bypass via XFF)."""

from django.test import SimpleTestCase, override_settings

from permissoes.throttle import ip_do_request


def _request(meta: dict):
    class R:  # noqa: D401 — stub mínimo de HttpRequest
        META = meta

    return R()


class TestIpDoRequest(SimpleTestCase):
    def test_sem_xff_usa_remote_addr(self):
        r = _request({"REMOTE_ADDR": "10.0.0.7"})
        assert ip_do_request(r) == "10.0.0.7"

    def test_xff_forgado_sem_proxy_confiavel_e_ignorado(self):
        """#17: cliente forja XFF a cada tentativa — throttle segue no IP real."""
        r = _request({"REMOTE_ADDR": "203.0.113.9", "HTTP_X_FORWARDED_FOR": "1.2.3.4"})
        assert ip_do_request(r) == "203.0.113.9"

    @override_settings()
    def test_xff_aceito_com_proxy_confiavel(self):
        ips = ip_do_request.__globals__["THROTTLE_PROXY_IPS"]
        proxy = "10.0.0.254"
        ip_do_request.__globals__["THROTTLE_PROXY_IPS"] = frozenset({proxy})
        try:
            r = _request(
                {
                    "REMOTE_ADDR": proxy,
                    "HTTP_X_FORWARDED_FOR": "1.2.3.4, 5.6.7.8",
                }
            )
            # O hop mais confiável é o último anexado pelo proxy visível.
            assert ip_do_request(r) == "5.6.7.8"
        finally:
            ip_do_request.__globals__["THROTTLE_PROXY_IPS"] = ips

    @override_settings()
    def test_cadeia_de_proxies_confiaveis_descarta_hops(self):
        ips = ip_do_request.__globals__["THROTTLE_PROXY_IPS"]
        ip_do_request.__globals__["THROTTLE_PROXY_IPS"] = frozenset({"10.0.0.254", "10.0.0.253"})
        try:
            r = _request(
                {
                    "REMOTE_ADDR": "10.0.0.254",
                    "HTTP_X_FORWARDED_FOR": "1.2.3.4, 10.0.0.253",
                }
            )
            assert ip_do_request(r) == "1.2.3.4"
        finally:
            ip_do_request.__globals__["THROTTLE_PROXY_IPS"] = ips

    @override_settings()
    def test_xff_todo_de_proxies_confiaveis_cai_no_remoto(self):
        ips = ip_do_request.__globals__["THROTTLE_PROXY_IPS"]
        ip_do_request.__globals__["THROTTLE_PROXY_IPS"] = frozenset({"10.0.0.254"})
        try:
            r = _request(
                {
                    "REMOTE_ADDR": "10.0.0.254",
                    "HTTP_X_FORWARDED_FOR": "10.0.0.254",
                }
            )
            assert ip_do_request(r) == "10.0.0.254"
        finally:
            ip_do_request.__globals__["THROTTLE_PROXY_IPS"] = ips
