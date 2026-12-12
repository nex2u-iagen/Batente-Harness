# TRACE: 008-alta-coesao-baixo-acoplamento | Valida `# TRACE:` em todos .py | sha256:586ad5aa
#!/usr/bin/env python3
"""Valida rastreabilidade bidirecional: todo .py tem # TRACE: na linha 1 batendo com matriz central.

Uso:
    python scripts/validate_traceability.py            # valida (fora da matriz = ERRO)
    python scripts/validate_traceability.py --sync     # adiciona/corrige linhas na matriz
    python scripts/validate_traceability.py --inject   # (re)injeta # TRACE: nos .py mapeados
    python scripts/validate_traceability.py --fix-hash # sinônimo de --inject (recalcula hashes)

Exclusões espelham o ``extend-exclude`` do ruff (tooling do Reversa, node_modules)
mais ``migrations`` em qualquer profundidade — mesma fronteira do lint.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import re
import sys
from pathlib import Path

# Configuração
MATRIX_FILE = Path("_reversa_forward/008-alta-coesao-baixo-acoplamento/traceability_matrix.md")
PROJECT_ROOT = Path(".")
EXCLUDE_DIRS = {
    ".venv",
    "__pycache__",
    ".git",
    "node_modules",
    "data",
    "logs",
    "staticfiles",
    "media",
    # tooling (espelha [tool.ruff] extend-exclude)
    ".agents",
    ".claude",
    ".reversa",
    ".opencode",
    "_reversa_sdd",
    "_reversa_docs",
    "_reversa_forward",
    "_reversa_refactor",
    "_reversa_bugs",
}
EXCLUDE_PARTS = {"migrations"}

TRACE_PATTERN = re.compile(
    r"^# TRACE: 008-alta-coesao-baixo-acoplamento \| ([^|]+) \| sha256:([a-f0-9]{8})"
)
MATRIX_ENTRY_PATTERN = re.compile(r"\|\s*`([^`]+)`\s*\|\s*([^|]+)\s*\|")
PADRAO_LINHA_MATRIZ = re.compile(r"^\|\s*`([^`]+)`\s*\|")
PADRAO_SECAO = re.compile(r"^#{2,3} .+?\(`([^`]+)`\)")


def _excluido(py_file: Path) -> bool:
    """Está em diretório/parte excluído do escopo (lint + migrations)?"""
    return any(parte in EXCLUDE_DIRS or parte in EXCLUDE_PARTS for parte in py_file.parts)


def extract_matrix_entries() -> dict[str, str]:
    """Extrai entradas da matriz central: arquivo -> responsabilidade."""
    if not MATRIX_FILE.exists():
        print(f"❌ Matriz não encontrada: {MATRIX_FILE}")
        return {}

    entries = {}
    content = MATRIX_FILE.read_text(encoding="utf-8")

    # Procura linhas de tabela com arquivo em backticks
    for line in content.splitlines():
        match = MATRIX_ENTRY_PATTERN.search(line)
        if match:
            filepath = match.group(1).strip()
            responsibility = match.group(2).strip()
            if filepath.endswith(".py"):
                entries[filepath] = responsibility

    print(f"📋 Matriz carregada: {len(entries)} arquivos .py mapeados")
    return entries


def find_python_files() -> list[Path]:
    """Encontra todos os arquivos .py do escopo (excluindo tooling e migrations)."""
    return [p for p in PROJECT_ROOT.rglob("*.py") if not _excluido(p)]


def _sanitizar(texto: str) -> str:
    """Responsabilidade em uma linha, sem `|` (quebraria a tabela/TRACE) nem crase."""
    return " ".join(texto.replace("|", "—").replace("`", "'").split())[:160]


def _gerar_responsabilidade(rel_path: str) -> str:
    """Responsabilidade para a matriz: docstring do módulo ou heurística de caminho."""
    try:
        texto = (PROJECT_ROOT / rel_path).read_text(encoding="utf-8")
    except OSError:
        texto = ""

    try:
        doc = ast.get_docstring(ast.parse(texto))
    except SyntaxError:
        doc = None
    if doc:
        primeira = doc.strip().splitlines()[0].strip()
        if primeira:
            return _sanitizar(primeira)

    partes = rel_path.split("/")
    nome = partes[-1]
    app = partes[0] if len(partes) > 1 else "raiz"

    if nome == "__init__.py":
        return _sanitizar(f"Pacote {'/'.join(partes[:-1])} — importações e exports")
    if "tests" in partes or nome.startswith("test_"):
        stem = nome[:-3] if nome.endswith(".py") else nome
        tema = stem[5:] if stem.startswith("test_") else stem
        return _sanitizar(f"Testes de {app}: {tema.replace('_', ' ')}")
    if rel_path == "manage.py":
        return "Entry point da CLI do Django (manage.py)"
    mapa = {
        "apps.py": "Configuração do app {app} (Django AppConfig)",
        "models.py": "Modelos do app {app}",
        "views.py": "Views do app {app}",
        "urls.py": "Rotas/URLs do app {app}",
        "admin.py": "Registro admin do app {app}",
        "tasks.py": "Celery tasks do app {app}",
        "conftest.py": "Fixtures pytest de {app}",
    }
    if nome in mapa:
        return mapa[nome].format(app=app)
    return _sanitizar(f"Módulo {rel_path}")


def _resolver_caminho(bruto: str, secao_dir: str, rels: set[str], por_basename: dict) -> str | None:
    """Caminho real de uma linha da matriz (direto, por seção ou basename único)."""
    if bruto in rels:
        return bruto
    if secao_dir:
        candidato = f"{secao_dir}/{bruto}"
        if candidato in rels:
            return candidato
    candidatos = por_basename.get(Path(bruto).name, [])
    if len(candidatos) == 1:
        return candidatos[0]
    return None


def sincronizar_matriz(py_files: list[Path]) -> tuple[int, int, int, list[str]]:
    """Sincroniza a matriz com o filesystem.

    Corrige caminhos relativos às seções, remove linhas de arquivos que não
    existem mais, deduplica e anexa linhas para todo .py ainda sem entrada.

    Returns:
        ``(corrigidas, removidas, adicionadas, ambiguas)``.
    """
    rels = {str(p.relative_to(PROJECT_ROOT)).replace("\\", "/") for p in py_files}
    por_basename: dict[str, list[str]] = {}
    for caminho in sorted(rels):
        por_basename.setdefault(Path(caminho).name, []).append(caminho)

    linhas = MATRIX_FILE.read_text(encoding="utf-8").splitlines()
    saida: list[str] = []
    secao_dir = ""
    vistos: set[str] = set()
    corrigidas = removidas = 0
    ambiguas: list[str] = []

    for linha in linhas:
        if re.match(r"^#{2,3} ", linha):
            m_secao = PADRAO_SECAO.match(linha)
            secao_dir = m_secao.group(1).rstrip("/") if m_secao else ""

        m = PADRAO_LINHA_MATRIZ.match(linha)
        if not m:
            saida.append(linha)
            continue
        bruto = m.group(1).strip()
        if not bruto.endswith(".py"):
            saida.append(linha)
            continue

        resolvido = _resolver_caminho(bruto, secao_dir, rels, por_basename)
        if resolvido is None:
            if not por_basename.get(Path(bruto).name):
                removidas += 1  # arquivo não existe em lugar nenhum: linha morta
                continue
            ambiguas.append(bruto)  # não destrói informação: fica aviso p/ ajuste manual
            saida.append(linha)
            continue
        if resolvido in vistos:
            removidas += 1  # duplicata (mesmo arquivo em duas seções)
            continue
        vistos.add(resolvido)
        if resolvido != bruto:
            linha = linha.replace(f"`{bruto}`", f"`{resolvido}`", 1)
            corrigidas += 1
        saida.append(linha)

    faltantes = sorted(rels - vistos)
    if faltantes:
        bloco = ["", "## Cobertura Completa (sync automático)", ""]
        bloco += [
            f"| `{rel}` | {_gerar_responsabilidade(rel)} | — | — | Não | — |" for rel in faltantes
        ]
        saida.extend(bloco)

    total = len(vistos) + len(faltantes)
    for indice, linha_secao in enumerate(saida):
        if linha_secao.startswith("> Total de arquivos mapeados:"):
            saida[indice] = (
                f"> Total de arquivos mapeados: **{total}** (exceto tooling do Reversa, "
                "node_modules e migrations — mesma fronteira do ruff)"
            )
            break

    MATRIX_FILE.write_text("\n".join(saida) + "\n", encoding="utf-8")
    return corrigidas, removidas, len(faltantes), ambiguas


def validate_file(py_file: Path, matrix: dict[str, str]) -> list[str]:
    """Valida um arquivo: tem TRACE na linha 1? Bate com matriz? Hash confere?"""
    errors = []

    try:
        content = py_file.read_text(encoding="utf-8")
    except Exception as e:
        return [f"{py_file}: Erro ao ler: {e}"]

    lines = content.splitlines()
    if not lines:
        return [f"{py_file}: Arquivo vazio"]

    first_line = lines[0].strip()
    match = TRACE_PATTERN.match(first_line)

    if not match:
        return [f"{py_file}: SEM # TRACE: na linha 1 (encontrado: '{first_line[:80]}')"]

    responsibility, file_hash = match.groups()
    responsibility = responsibility.strip()

    # Verifica se responsabilidade está na matriz
    rel_path = str(py_file.relative_to(PROJECT_ROOT)).replace("\\", "/")
    if rel_path not in matrix:
        return [f"{py_file}: Arquivo NÃO está na matriz central"]

    expected_responsibility = matrix[rel_path]
    if responsibility != expected_responsibility:
        errors.append(
            f"{py_file}: Responsabilidade diverge\n"
            f"  Arquivo:  '{responsibility}'\n"
            f"  Matriz:   '{expected_responsibility}'"
        )

    # Verifica hash (SHA256 dos primeiros 800 chars do arquivo sem a linha TRACE)
    content_for_hash = "\n".join(lines[1:])[:800]
    expected_hash = hashlib.sha256(content_for_hash.encode("utf-8")).hexdigest()[:8]
    if file_hash != expected_hash:
        errors.append(
            f"{py_file}: Hash diverge\n  Arquivo: {file_hash}\n  Esperado: {expected_hash}"
        )

    return errors


def add_trace_to_file(py_file: Path, responsibility: str) -> bool:
    """Adiciona ou atualiza # TRACE: na linha 1 do arquivo (preserva newline final)."""
    try:
        content = py_file.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"  ⚠️  não foi possível ler {py_file}: {exc}")
        return False

    lines = content.splitlines()
    newline_final = "\n" if content.endswith("\n") or not content else ""

    if TRACE_PATTERN.match(lines[0].strip()) if lines else False:
        content_for_hash = "\n".join(lines[1:])[:800]
    else:
        content_for_hash = "\n".join(lines)[:800]
    file_hash = hashlib.sha256(content_for_hash.encode("utf-8")).hexdigest()[:8]

    trace_line = (
        f"# TRACE: 008-alta-coesao-baixo-acoplamento | {responsibility} | sha256:{file_hash}"
    )

    if not lines:
        # pacote vazio (ex.: __init__.py): vira só a linha TRACE
        new_content = trace_line + newline_final
    elif TRACE_PATTERN.match(lines[0].strip()):
        new_content = trace_line + "\n" + "\n".join(lines[1:]) + newline_final
    else:
        new_content = trace_line + "\n" + content

    try:
        py_file.write_text(new_content, encoding="utf-8")
        return True
    except OSError as exc:
        print(f"  ⚠️  não foi possível escrever {py_file}: {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida rastreabilidade do projeto")
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Sincroniza a matriz: corrige caminhos, remove linhas mortas e anexa faltantes",
    )
    parser.add_argument(
        "--inject", action="store_true", help="Injeta # TRACE: em todos os arquivos mapeados"
    )
    parser.add_argument(
        "--fix-hash", action="store_true", help="Sinônimo de --inject (recalcula hashes)"
    )
    args = parser.parse_args()

    print("🔍 Validando rastreabilidade...")

    py_files = find_python_files()
    print(f"📁 Arquivos .py no escopo: {len(py_files)}")

    if args.sync:
        print("🔄 Sincronizando matriz com o filesystem...")
        corrigidas, removidas, adicionadas, ambiguas = sincronizar_matriz(py_files)
        print(
            f"✅ Matriz: +{adicionadas} linhas, {corrigidas} caminhos corrigidos, "
            f"{removidas} linhas mortas/duplicadas removidas"
        )
        for bruto in ambiguas:
            print(f"  ⚠️  linha ambígua mantida (ajustar à mão): {bruto}")

    matrix = extract_matrix_entries()
    if not matrix:
        print("❌ Matriz vazia ou não encontrada")
        return 1

    if args.inject or args.fix_hash:
        print("💉 Injetando/atualizando TRACE nos arquivos mapeados...")
        injetados = 0
        for py_file in py_files:
            rel_path = str(py_file.relative_to(PROJECT_ROOT)).replace("\\", "/")
            if rel_path in matrix:
                if add_trace_to_file(py_file, matrix[rel_path]):
                    injetados += 1
        print(f"✅ TRACE atualizados: {injetados} arquivos")

    all_errors: list[str] = []
    for py_file in py_files:
        rel_path = str(py_file.relative_to(PROJECT_ROOT)).replace("\\", "/")
        if rel_path not in matrix:
            all_errors.append(f"{rel_path}: fora da matriz (rode --sync para mapear)")
            continue
        all_errors.extend(validate_file(py_file, matrix))

    if all_errors:
        print(f"\n❌ ERROS DE RASTREABILIDADE ({len(all_errors)}):")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print(f"\n✅ RASTREABILIDADE VÁLIDA: {len(py_files)} arquivos verificados")
    return 0


if __name__ == "__main__":
    sys.exit(main())
