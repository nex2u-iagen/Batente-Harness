# TRACE: 008-alta-coesao-baixo-acoplamento | O setup do piloto nunca imprime segredo — nem prefixo. | sha256:835b8142
"""O setup do piloto nunca imprime segredo — nem prefixo.

O resumo do ``scripts/setup_leigo.sh`` imprimia os primeiros caracteres de
``DJANGO_SECRET_KEY`` (20), ``POSTGRES_PASSWORD`` (8), ``VAULT_TOKEN`` (4) e
``E2B_API_KEY`` (4). Prefixo de segredo é segredo: quem lê o terminal (ou um
log de sessão gravado) ganha material para ataque. O resumo deve mostrar só
**presença**.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# O `conftest.py` da raiz consulta o banco na fixture de sessão (seed do
# superuser), então qualquer arquivo da suíte precisa do banco preparado —
# mesmo quando o teste em si só lê um arquivo do repositório.
pytestmark = pytest.mark.django_db

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "setup_leigo.sh"

SEGREDOS = ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "VAULT_TOKEN", "E2B_API_KEY")


def test_setup_nao_imprime_prefixo_de_segredo():
    ofensores = [
        f"{numero}: {linha.strip()}"
        for numero, linha in enumerate(SCRIPT.read_text(encoding="utf-8").splitlines(), 1)
        if "cut -c" in linha and any(chave in linha for chave in SEGREDOS)
    ]

    assert not ofensores, (
        "prefixo de segredo impresso no terminal (remova o `cut -c` e mostre "
        "só a presença):\n" + "\n".join(ofensores)
    )


def test_resumo_mostra_presenca_dos_segredos():
    """O resumo continua útil: diz se cada segredo está definido."""
    texto = SCRIPT.read_text(encoding="utf-8")

    for chave in SEGREDOS:
        assert f'"{chave}:' in texto or f"{chave}:" in texto, (
            f"o resumo deveria informar a presença de {chave}"
        )
