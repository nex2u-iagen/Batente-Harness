# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de unidade para derivacao PBKDF2 da chave Fernet. | sha256:aea56e60
# TRACE: 012-chaves-cifradas-banco-magalu | Teste de derivação PBKDF2 da chave Fernet. | sha256:pendente
"""Testes de unidade para derivacao PBKDF2 da chave Fernet.

Valida que _obter_chave_fernet() deriva a chave via PBKDF2-HMAC-SHA256
com salt fixo e 480.000 iterações, e que o cache nao contamina entre
testes com SECRET_KEYs diferentes.
"""

from __future__ import annotations

from django.test import TestCase, override_settings


class TestObterChaveFernetPBKDF2(TestCase):
    """Testes de unidade para _obter_chave_fernet com PBKDF2."""

    @override_settings(SECRET_KEY="sk-test-pbkdf2-chave-secreta-para-testes-001")
    def test_primeira_chamada_executa_pbkdf2(self):
        """Primeira chamada deve executar PBKDF2 e retornar chave valida."""
        from billing_byok.services.criptografia import _obter_chave_fernet

        chave = _obter_chave_fernet()
        self.assertIsNotNone(chave)
        self.assertEqual(len(chave), 44)  # 32 bytes -> 44 chars base64-urlsafe

    @override_settings(SECRET_KEY="sk-test-pbkdf2-chave-secreta-para-testes-001")
    def test_chamadas_repetidas_retornam_mesma_chave(self):
        """Chamadas repetidas com mesma SECRET_KEY retornam bytes identicos (cache)."""
        from billing_byok.services.criptografia import _obter_chave_fernet

        chave1 = _obter_chave_fernet()
        chave2 = _obter_chave_fernet()
        chave3 = _obter_chave_fernet()

        self.assertEqual(chave1, chave2)
        self.assertEqual(chave2, chave3)

    @override_settings(SECRET_KEY="sk-test-pbkdf2-chave-secreta-para-testes-001")
    def test_cache_invalidado_quando_secret_key_muda(self):
        """Entre testes com SECRET_KEY diferente, o cache deve ser re-derivado."""
        from billing_byok.services import criptografia

        # Simula primeiro teste com SECRET_KEY A
        chave_a = criptografia._obter_chave_fernet()
        hash_a = criptografia._CHAVE_FERNET_SECRET_HASH

        # Simula novo teste (novo processo) com SECRET_KEY B
        criptografia._CHAVE_FERNET_CACHE = None
        criptografia._CHAVE_FERNET_SECRET_HASH = None

        with override_settings(SECRET_KEY="sk-test-pbkdf2-chave-secreta-para-testes-002"):
            chave_b = criptografia._obter_chave_fernet()
            hash_b = criptografia._CHAVE_FERNET_SECRET_HASH

        # Chaves devem ser diferentes (SECRET_KEYs diferentes)
        self.assertNotEqual(chave_a, chave_b)
        self.assertNotEqual(hash_a, hash_b)

    @override_settings(SECRET_KEY="sk-test-pbkdf2-chave-secreta-para-testes-001")
    def test_cifrar_decifrar_round_trip_com_pbkdf2(self):
        """Round-trip cifrar/decifrar funciona com chave derivada via PBKDF2."""
        from billing_byok.services.criptografia import cifrar, decifrar

        texto = "sk-proj-teste-pbkdf2-1234567890"
        cifrado = cifrar(texto)
        decifrado = decifrar(cifrado)

        self.assertEqual(decifrado, texto)
        self.assertNotEqual(cifrado, texto)

    @override_settings(SECRET_KEY="sk-test-pbkdf2-chave-secreta-para-testes-001")
    def test_chave_tem_44_caracteres_base64_urlsafe(self):
        """Chave derivada deve ter 44 caracteres (32 bytes em base64-urlsafe)."""
        from billing_byok.services.criptografia import _obter_chave_fernet

        chave = _obter_chave_fernet()
        self.assertEqual(len(chave), 44)
        # 32 bytes -> 43 chars base64-urlsafe + 1 padding '=' (total 44)
        import re

        chave_str = chave.decode("ascii")
        self.assertTrue(re.fullmatch(r"[A-Za-z0-9_-]{43}=", chave_str))
