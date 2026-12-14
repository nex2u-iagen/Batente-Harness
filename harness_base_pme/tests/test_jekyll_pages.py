# TRACE: 008-alta-coesao-baixo-acoplamento | Garante que o GitHub Pages (Jekyll) não quebra por tag Liquid no Markdown. | sha256:7d78819d
# TRACE: 030-ci-cd-jekyll | Garante que o build do GitHub Pages (Jekyll) não quebra por Liquid | sha256:pendente
"""Garante que o GitHub Pages (Jekyll) não quebra por tag Liquid no Markdown.

O job ``pages-build-deployment`` renderiza o repositório com Jekyll, que
interpreta ``{% ... %}`` mesmo dentro de code span. Uma tag de template
Django citada num ``.md`` derruba o build com
``Liquid syntax error (line N): Unknown tag 'url'``.

Jekyll ignora diretórios com prefixo ``_`` e ocultos; só o que ele renderiza
é verificado aqui.
"""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]

# Diretórios de trabalho/artefato que o Pages não publica.
IGNORADOS = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    "data",
    "logs",
    "staticfiles",
    "media",
    "decks",
    "mira-templates",
}

TAG_LIQUID = re.compile(r"\{%")


def _markdowns_publicados() -> list[Path]:
    """Markdown que o Jekyll renderiza (fora de `_*`, ocultos e artefatos)."""
    publicados = []
    for caminho in RAIZ.rglob("*.md"):
        partes = caminho.relative_to(RAIZ).parts
        if partes[0].startswith(("_", ".")) or any(p in IGNORADOS for p in partes):
            continue
        publicados.append(caminho)
    return publicados


def test_markdown_publicado_nao_tem_tag_liquid():
    ofensores = []
    for caminho in _markdowns_publicados():
        for numero, linha in enumerate(
            caminho.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1
        ):
            if TAG_LIQUID.search(linha):
                ofensores.append(f"{caminho.relative_to(RAIZ)}:{numero}: {linha.strip()}")

    assert not ofensores, (
        "Jekyll (GitHub Pages) falha com tag Liquid nesses arquivos — "
        "escreva a tag como texto (sem `{%`):\n" + "\n".join(ofensores)
    )
