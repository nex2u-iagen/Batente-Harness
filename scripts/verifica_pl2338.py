# TRACE: 008-alta-coesao-baixo-acoplamento | Verifica que nenhum arquivo do repo afirma que PL 2338/2023 é Lei 15.160/2025. | sha256:9baf4de7
#!/usr/bin/env python3
# TRACE: 018-pl-2338-nao-e-lei | Script anti-regressão: garante que PL 2338/2023 não seja afirmado como Lei 15.160/2025. | sha256:pendente
"""Verifica que nenhum arquivo do repo afirma que PL 2338/2023 é Lei 15.160/2025.

O PL 2338/2023 é um projeto de lei em tramitação, não é lei. A Lei 15.160/2025
trata do Código Penal (atenuante etária e prescrição em crimes sexuais contra
a mulher) — não tem relação com IA.

Este script é executado independentemente do pytest-django (que força conexão
com banco) pois apenas lê arquivos de texto.

Ignora contextos negativos (ex: "PL 2338 não é Lei 15.160").
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Padrões que NÃO devem aparecer em afirmação positiva em nenhum arquivo do repo.
PATTERNS_PROIBIDOS = [
    re.compile(r"Lei\s*15\.160", re.IGNORECASE),
    re.compile(r"PL\s+2338.*Lei", re.IGNORECASE),
]

# Palavras que indicam contexto negativo (não é uma afirmação positiva).
PALAVRAS_NEGATIVAS = {"não", "nao", "nunca", "nem", "nem mesmo"}

# Extensões de arquivo a serem verificadas.
EXTENSOES_VERIFICAR = {".py", ".md", ".env", ".example", ".html", ".txt"}

# Diretórios raiz a varrer (evita .venv, node_modules, .git, etc.).
DIRS_RAIZ = {
    Path("agente_runtime"),
    Path("permissoes"),
    Path("interface_no_code"),
    Path("docs"),
    Path("tests"),
    Path("billing_byok"),
    Path("harness_base_pme"),
    Path("observabilidade"),
    Path("multi_tenant"),
    Path("skills"),
    Path("contexto"),
    Path("memoria"),
    Path("rag"),
    Path("auditoria"),
    Path("plugin"),
    Path("mcp_hub"),
    Path("a2a_hub"),
    Path("verificacao"),
    Path("super_admin"),
}


def _arquivos_do_repo() -> list[Path]:
    """Lista arquivos de texto relevantes do repositório."""
    arquivos: list[Path] = []
    excluir = {Path("tests/test_pl2338_nao_e_lei.py")}
    for raiz in DIRS_RAIZ:
        if not raiz.exists():
            continue
        for caminho in raiz.rglob("*"):
            if not caminho.is_file():
                continue
            if caminho in excluir:
                continue
            if caminho.suffix in EXTENSOES_VERIFICAR or caminho.name == ".env.example":
                arquivos.append(caminho)
    return sorted(arquivos)


def _eh_contexto_negativo(conteudo: str, inicio: int, fim: int, janela: int = 80) -> bool:
    """Verifica se há palavras negativas (não, nunca) numa janela ao redor da ocorrência."""
    trecho = conteudo[max(0, inicio - janela) : fim + janela].lower()
    return any(palavra in trecho for palavra in PALAVRAS_NEGATIVAS)


def main() -> int:
    falhas = 0
    total = 0
    for caminho in _arquivos_do_repo():
        try:
            conteudo = caminho.read_text(encoding="utf-8")
        except (UnicodeDecodeError, PermissionError, OSError):
            print(f"SKIP (não pôde ler): {caminho}")
            continue

        total += 1
        for padrao in PATTERNS_PROIBIDOS:
            for match in padrao.finditer(conteudo):
                if _eh_contexto_negativo(conteudo, match.start(), match.end()):
                    continue  # Contexto negativo: "PL 2338 não é Lei" — OK
                print(
                    f"FALHA: {caminho} afirma padrão proibido: {padrao.pattern}. "
                    "PL 2338/2023 é projeto de lei em tramitação, não Lei 15.160/2025."
                )
                falhas += 1

    if falhas:
        print(f"\n{falhas} arquivo(s) com padrão proibido encontrado(s).")
        return 1

    print(f"Verificado {total} arquivo(s) — nenhum padrão proibido encontrado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
