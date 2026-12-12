# TRACE: 008-alta-coesao-baixo-acoplamento | Ratchet de testes: falhas legadas podem diminuir, nunca aumentar. | sha256:b7bf7d6b
# TRACE: 008-alta-coesao-baixo-acoplamento | Ratchet de testes: falhas legadas podem diminuir, nunca aumentar. | sha256:pendente
"""Ratchet de testes: falhas legadas podem diminuir, nunca aumentar.

Espelha o ``scripts/lint_ratchet.py`` para a suíte de testes. O repositório
carrega falhas pré-existentes causadas por divergência entre testes antigos e
comportamento endurecido da produção (allowlist de binários, departamento
``Geral`` automático, testes que leem o próprio texto etc.). Sem este gate o
CI fica vermelho para sempre e ninguém percebe uma regressão nova no meio do
ruído.

Comportamento:

* roda ``python -m pytest`` e coleta os IDs de ``FAILED``/``ERROR``;
* **falha** se aparecer ID fora de ``scripts/pytest-baseline.txt``;
* passa quando a suíte mantém ou reduz a lista (sugerindo ``--update``).

Uso:
    uv run python scripts/pytest_ratchet.py            # gate (CI)
    uv run python scripts/pytest_ratchet.py --show     # só relatório
    uv run python scripts/pytest_ratchet.py --update   # grava novo baseline
    uv run python scripts/pytest_ratchet.py -- -- path/to/teste.py

A lista de dívidas conhecidas e o procedimento para reduzi-la estão em
``docs/divida-testes-legados.md``.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BASELINE_PADRAO = RAIZ / "scripts" / "pytest-baseline.txt"
LINHA_FALHA = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)")
CODIGO_SEM_TESTES = 5


def rodar_pytest(extra: list[str]) -> tuple[int, list[str], str]:
    """Executa a suíte e devolve (exit code, IDs com falha, saída completa)."""
    comando = [sys.executable, "-m", "pytest", "-q", "--tb=no", "-p", "no:warnings"]
    comando.extend(extra)
    ambiente = dict(os.environ)
    ambiente.setdefault("NO_COLOR", "1")
    processo = subprocess.run(
        comando,
        cwd=RAIZ,
        capture_output=True,
        text=True,
        env=ambiente,
        check=False,
    )
    saida = processo.stdout + processo.stderr
    falhas: list[str] = []
    for linha in saida.splitlines():
        achado = LINHA_FALHA.match(linha.strip())
        if achado:
            falhas.append(achado.group(1))
    return processo.returncode, sorted(set(falhas)), saida


def ler_baseline(caminho: Path) -> list[str]:
    """Lê os IDs congelados (uma linha por ID, ignorando vazias e comentários)."""
    if not caminho.exists():
        return []
    return sorted(
        {
            linha.strip()
            for linha in caminho.read_text(encoding="utf-8").splitlines()
            if linha.strip() and not linha.lstrip().startswith("#")
        }
    )


def gravar_baseline(caminho: Path, falhas: list[str]) -> None:
    """Grava o baseline em ordem estável (diff limpo em revisão)."""
    caminho.write_text("\n".join(falhas) + ("\n" if falhas else ""), encoding="utf-8")


def _rotulo(caminho: Path) -> str:
    """Caminho relativo à raiz quando possível; senão o absoluto."""
    try:
        return str(caminho.resolve().relative_to(RAIZ))
    except ValueError:
        return str(caminho)


def main(argv: list[str] | None = None) -> int:
    """Compara a suíte atual com o baseline congelado."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=BASELINE_PADRAO)
    parser.add_argument("--update", action="store_true", help="congela o estado atual")
    parser.add_argument("--show", action="store_true", help="só mostra o relatório")
    parser.add_argument("pytest_args", nargs="*", help="argumentos extras para o pytest")
    args = parser.parse_args(argv)

    print("🐍 Ratchet de testes: comparando a suíte com o baseline...", flush=True)
    codigo, atuais, saida = rodar_pytest(args.pytest_args)
    baseline = ler_baseline(args.baseline)

    if args.show:
        print(f"Baseline: {len(baseline)} falha(s) congelada(s)")
        print(f"Suíte atual: {len(atuais)} falha(s)")
        return 0

    if args.update:
        gravar_baseline(args.baseline, atuais)
        print(f"✅ Baseline atualizado: {len(atuais)} falha(s) congelada(s) em {args.baseline}")
        return 0

    if codigo not in (0, 1, CODIGO_SEM_TESTES) or (codigo != 0 and not atuais):
        print("❌ O pytest não chegou a executar a suíte (erro interno/coleta).", file=sys.stderr)
        print(saida[-4000:], file=sys.stderr)
        return 2

    novas = sorted(set(atuais) - set(baseline))
    corrigidas = sorted(set(baseline) - set(atuais))
    parcial = bool(args.pytest_args)

    if novas:
        print(f"❌ {len(novas)} falha(s) fora do baseline:", file=sys.stderr)
        for teste in novas:
            print(f"  - {teste}", file=sys.stderr)
        print(saida[-6000:], file=sys.stderr)
        print(
            "\nSe for dívida legada nova e consciente, o PR precisa atualizar "
            f"{_rotulo(args.baseline)} com justificativa.",
            file=sys.stderr,
        )
        return 1

    if corrigidas and not parcial:
        print(
            f"🎉 {len(corrigidas)} falha(s) do baseline passaram. "
            "Rode --update para congelar o ganho (e reduza a dívida)."
        )
        for teste in corrigidas:
            print(f"  + {teste}")
        return 0

    if parcial:
        print(
            f"⚠️  Execução parcial ({len(atuais)} falha(s) na seleção). "
            "Só o gate completo bloqueia merge."
        )
        return 0

    print(f"✅ Nenhuma falha nova. Dívida congelada: {len(baseline)} teste(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
