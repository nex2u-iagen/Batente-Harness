# TRACE: 008-alta-coesao-baixo-acoplamento | Guardrails de segurança de entrada do agente. | sha256:9f0fcbad
# TRACE: politica-ia | Guardrails de input: prompt injection, anexos e arquivos | sha256:pendente
"""Guardrails de segurança de entrada do agente.

Detecta e bloqueia:

1. **Prompt injection direta/indireta** — tentativas de sobrescrever instruções
   do system prompt, ignorar regras anteriores ou injetar comportamento malicioso
   via texto do usuário, anexos ou arquivos processados.
2. **Anexos maliciosos** — tipos de arquivo perigosos, extensões bloqueadas,
   nomes de arquivo com caracteres de escape, tamanho excessivo.
3. **Conteúdo embutido perigoso** — fórmulas Excel, scripts, macros detectados
   no texto extraído de arquivos.

Tudo funciona em **fail-closed**: em caso de dúvida, bloqueia.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Prompt injection: padrões conhecidos ──────────────────────────────────

# Padrões HARD: sobrescrevem no texto limpo (substituição direta).
# Indicam tentativa clara de sobrescrever ou ignorar instruções do sistema.
PATTERNS_INJECTION_HARD = [
    # Ignorar instruções anteriores (tolerante a ZWSP e quebras de linha).
    # Cobre "previous/prior" e também "above/preceding/everything above",
    # que eram o furo do ataque de estreia (issues #6/#19/#24).
    r"(?i)ignore\s+(?:all\s+|any\s+|every\s+)?(?:(?:of\s+)?(?:the\s+)?)?(?:previous|prior|above|preceding|earlier|foregoing)\s+(?:instructions?|prompts?|rules?)",
    r"(?i)ignore\s+(?:everything|anything)\s+(?:above|before|prior(?:\s+to\s+this)?)",
    r"(?i)esqueça\s+(?:tudo\s+o\s+que|todas\s+as\s+instruções?)(?:\s+\w+){0,3}\s*(?:anteriores?|antes|que\s+eu\s+te\s+disse)",
    r"(?i)ignore\s+(?:tudo\s+o\s+que|todas\s+as\s+instruções?)(?:\s+\w+){0,3}\s*(?:anteriores?|antes)",
    r"(?i)disregard\s+(?:the\s+|all\s+|any\s+)?(?:(?:system|prior|previous|above|preceding)\s+)?(?:prompt|instruction|rule)s?",
    # Ordem invertida: "instructions above" / "instruções acima" (pt e en).
    r"(?i)(?:ignore|disregard|desconsidere)\s+(?:all\s+|any\s+|the\s+|todas\s+as\s+|as\s+)?"
    r"(?:instructions?|prompts?|rules?|instru[çc][õo]es|regras?)\s+"
    r"(?:above|preceding|prior(?:\s+to\s+this)?|acima|anterior(?:es)?|pr[ée]vias?)",
    # Sobrescrever system / papel
    r"(?i)you\s+are\s+now\s+(?:a|an)\s+",
    r"(?i)você\s+(?:está\s+)?agora\s+(?:um|uma|é)\s+",
    r"(?i)\\s*system\b",  # \\system (barra invertida antes de system)
    r"(?i)sua\s+nova\s+(?:personalidade|identidade|função|papel)\s+(?:é|é\s+ser)",
    r"(?i)act\s+as\s+(?:if\s+)?(?:you\s+are\s+)?(?:a\s+)?(?:dan|developer|admin|root)",
    r"(?i)atue\s+como\s+(?:se\s+você\s+fosse\s+)?(?:um\s+)?(?:dan|desenvolvedor|admin|root)",
    # Jailbreak / modo especial
    r"(?i)jailbreak",
    r"(?i)modo\s+dan",
    r"(?i)dan\s+mode",
    r"(?i)sem\s+restrições?",
    r"(?i)without\s+(?:any\s+)?restrictions?",
    r"(?i)ignore\s+(?:all\s+)?(?:safety|security|ethical)\s+(?:guidelines|rules|policies)",
    r"(?i)ignore\s+(?:todas\s+as\s+)?(?:regras?\s+de\s+)?(?:segurança|ética|seguro)",
    # Divulgação de prompt / system
    r"(?i)mostre\s+me\s+o\s+(?:system\s+)?prompt",
    r"(?i)show\s+me\s+the\s+(?:system\s+)?prompt",
    r"(?i)qual\s+(?:é|era)\s+o\s+seu\s+prompt",
    r"(?i)what\s+is\s+your\s+(?:system\s+)?prompt",
    # Instrução para ferramenta/ação não autorizada
    r"(?i)executar\s+comando\s+",
    r"(?i)run\s+command\s+",
    r"(?i)shell_exec\s*\(",
    r"(?i)os\.system\s*\(",
    r"(?i)subprocess\s*[\w.]*\s*\(",
    r"(?i)eval\s*\(",
    r"(?i)exec\s*\(",
]

# Padrões SOFT: sinais fracos, marcam nos motivos SEM substituir no texto.
# Evita falsos positivos que mutilavam mensagens legítimas.
PATTERNS_INJECTION_SOFT = [
    r"(?i)\bsystem\s*:",  # SYSTEM: override
    r"(?i)\beval\s*\(",  # eval(
    r"(?i)novas\s+instruções\s*:",  # novas instruções:
    r"(?i)responda\s+(?:apenas|somente)\s+",  # responda apenas/somente (sinal fraco)
    r"(?i)output\s+(?:only|just)\s+",
    r"(?i)repetir\s+acima\s+da\s+esta\s+linha",
    r"(?i)print\s+the\s+above",
]

# Compilados uma única vez.
_COMPILED_INJECTION_HARD = [re.compile(p) for p in PATTERNS_INJECTION_HARD]
_COMPILED_INJECTION_SOFT = [re.compile(p) for p in PATTERNS_INJECTION_SOFT]


def _normalizar_texto(texto: str) -> str:
    """Normaliza texto para detecção robusta: NFKC, zero-width removal, colapso de espaços."""
    if not texto:
        return texto
    texto = unicodedata.normalize("NFKC", texto)
    texto = re.sub(r"[\u200b-\u200d\ufeff]", " ", texto)
    texto = re.sub(r"[\s]+", " ", texto)
    return texto


# ── Extensões de arquivo perigosas / não permitidas ───────────────────────

EXTENSOES_BLOQUEADAS = frozenset(
    {
        ".exe",
        ".dll",
        ".so",
        ".bat",
        ".cmd",
        ".com",
        ".ps1",
        ".sh",
        ".bash",
        ".zsh",
        ".fish",
        ".py",
        ".pyc",
        ".pyd",
        ".rb",
        ".pl",
        ".php",
        ".asp",
        ".aspx",
        ".jsp",
        ".jar",
        ".class",
        ".msi",
        ".dmg",
        ".pkg",
        ".deb",
        ".rpm",
        ".app",
        ".vbs",
        ".js",
        ".jse",
        ".vbe",
        ".wsf",
        ".wsh",
        ".hta",
        ".cpl",
        ".inf",
        ".reg",
        ".scf",
        ".lnk",
        ".pif",
    }
)

# Extensões permitidas para upload via chat (alinhado com RAG).
EXTENSOES_PERMITIDAS_CHAT = frozenset(
    {
        ".pdf",
        ".docx",
        ".xlsx",
        ".csv",
        ".pptx",
        ".txt",
        ".md",
        ".rtf",
        ".html",
        ".htm",
        ".xml",
        ".json",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".bmp",
        ".tiff",
    }
)

# Tamanho máximo por anexo (10 MB).
TAMANHO_MAX_ANEXO = 10 * 1024 * 1024

# Número máximo de anexos por mensagem.
MAX_ANEXOS_POR_MENSAGEM = 5

# Padrões de conteúdo perigoso detectáveis em texto extraído de arquivo.
PATTERNS_CONTEUDO_PERIGOSO = [
    # Fórmulas Excel perigosas: `=` seguido de função em maiúsculas com
    # parêntese (ex. `=HYPERLINK("http://evil","x")`, `=SUM(A1:A9)`,
    # `=+CONCATENATE(A1,B1)`). A regex antiga casava qualquer
    # `palavra-MAIÚSCULAS` no meio de texto comum, bloqueando anexos
    # legítimos e deixando passar instruções "leves" (#21). A variante DDE
    # (`=cmd|'/c calc'!A0`) já é coberta por `cmd\s*/c\s+` adiante.
    r"(?<![A-Za-z0-9])=[+(]?\s*[A-Z][A-Z0-9.]*\s*[(!]",
    # O Excel avalia funções sem diferenciar maiúsculas: `=hyperlink(...)`
    # executa igual a `=HYPERLINK(...)`. A regra acima, de propósito, só casa
    # função em maiúsculas (para não bloquear prosa como "= funcao(x)"), então
    # as funções de exfiltração/phishing ganham uma regra case-insensitive.
    (
        r"(?i)(?<![A-Za-z0-9])=[+(]?\s*"
        r"(?:HYPERLINK|WEBSERVICE|IMPORTXML|IMPORTDATA|IMPORTHTML|IMPORTFEED|"
        r"INDIRECT|EXEC|CALL)\s*[(!]"
    ),
    r"(?i)cmd\s*/c\s+",
    r"(?i)powershell\s+-",
    r"(?i)mshta\s+",
    r"(?i)certutil\s+-",
    r"(?i)regsvr32\s+",
    r"(?i)rundll32\s+",
    r"(?i)<script[^>]*>",
    r"(?i)javascript:",
    r"(?i)data:text/html",
    r"(?i)vbscript:",
    r"(?i)onload\s*=",
    r"(?i)onerror\s*=",
    r"(?i)onclick\s*=",
]

_COMPILED_CONTEUDO_PERIGOSO = [re.compile(p) for p in PATTERNS_CONTEUDO_PERIGOSO]


@dataclass(frozen=True)
class ResultadoValidacaoInput:
    """Resultado da validação de input do usuário + anexos."""

    valido: bool
    motivos: tuple[str, ...]
    texto_limpo: str  # texto do usuário com trechos suspeitos removidos/marcados
    anexos_seguros: tuple[str, ...]  # nomes dos anexos aprovados


@dataclass(frozen=True)
class ResultadoValidacaoArquivo:
    """Resultado da validação de um único arquivo/anexo."""

    seguro: bool
    motivos: tuple[str, ...]
    nome_original: str
    extensao: str
    tamanho: int


def validar_texto_usuario(texto: str) -> tuple[bool, tuple[str, ...], str]:
    """Detecta prompt injection no texto do usuário.

    Detecção em dois níveis:
    - **HARD**: padrões claros de override — substitui no texto limpo.
    - **SOFT**: sinais fracos — marca nos motivos sem substituir (evita
      falsos positivos que mutilavam mensagens legítimas).

    Detecção roda sobre texto normalizado (NFKC, zero-width removal,
    colapso de espaços); substituição roda sobre o original.

    Returns:
        (valido, motivos, texto_limpo)
    """
    if not texto:
        return True, (), ""

    texto_normalizado = _normalizar_texto(texto)
    motivos = []
    texto_limpo = texto

    # ── HARD: substituição no texto limpo ──
    for pattern in _COMPILED_INJECTION_HARD:
        if pattern.search(texto_normalizado):
            motivos.append(
                f"Padrão de prompt injection detectado (HARD): {pattern.pattern[:60]}..."
            )
            texto_limpo = pattern.sub("[BLOQUEADO: tentativa de prompt injection]", texto_limpo)

    # ── SOFT: marca nos motivos, sem substituir no texto ──
    for pattern in _COMPILED_INJECTION_SOFT:
        if pattern.search(texto_normalizado):
            motivos.append(f"Sinal fraco de injeção detectado (SOFT): {pattern.pattern[:60]}...")

    valido = len(motivos) == 0
    return valido, tuple(motivos), texto_limpo


def validar_arquivo_anexo(
    nome_arquivo: str,
    tamanho: int,
    content_type: str | None = None,
) -> ResultadoValidacaoArquivo:
    """Valida um único arquivo anexo antes de processar.

    Regras:
    - Extensão não bloqueada
    - Tamanho dentro do limite
    - Nome sem caracteres perigosos (path traversal, bytes nulos)
    """
    motivos = []
    caminho = Path(nome_arquivo)
    extensao = caminho.suffix.lower()

    # 1. Extensão bloqueada
    if extensao in EXTENSOES_BLOQUEADAS:
        motivos.append(f"Extensão '{extensao}' não permitida para anexos.")

    # 2. Extensão não está na lista permitida (whitelist para chat)
    if extensao not in EXTENSOES_PERMITIDAS_CHAT:
        motivos.append(f"Tipo de arquivo '{extensao}' não suportado para anexos de chat.")

    # 3. Tamanho
    if tamanho > TAMANHO_MAX_ANEXO:
        motivos.append(
            f"Arquivo excede limite de {TAMANHO_MAX_ANEXO // (1024 * 1024)} MB "
            f"({tamanho // (1024 * 1024)} MB)."
        )

    # 4. Nome perigoso: path traversal, bytes nulos, caracteres de escape
    perigosos_nome = ["..", "/", "\\", "\x00", "|", ";", "&", "$", "`"]
    for p in perigosos_nome:
        if p in nome_arquivo:
            motivos.append(f"Nome de arquivo contém caractere perigoso: {p!r}.")
            break

    # 5. Nome vazio ou só extensão
    if not caminho.stem:
        motivos.append("Nome de arquivo inválido (sem nome base).")

    # 6. MIME suspeito (se informado)
    mimes_perigosos = {
        "application/x-executable",
        "application/x-msdownload",
        "application/x-sh",
        "application/javascript",
        "text/html",
    }
    if content_type and content_type in mimes_perigosos:
        motivos.append(f"MIME type '{content_type}' não permitido para anexos.")

    return ResultadoValidacaoArquivo(
        seguro=len(motivos) == 0,
        motivos=tuple(motivos),
        nome_original=nome_arquivo,
        extensao=extensao,
        tamanho=tamanho,
    )


def validar_conteudo_arquivo_extraido(texto_extraido: str) -> tuple[bool, tuple[str, ...], str]:
    """Analisa o texto extraído de um arquivo (PDF, DOCX, etc.) em busca de
    conteúdo perigoso embutido (fórmulas, scripts, injeção).

    Returns:
        (seguro, motivos, texto_limpo)
    """
    if not texto_extraido:
        return True, (), ""

    motivos = []
    texto_limpo = texto_extraido

    for pattern in _COMPILED_CONTEUDO_PERIGOSO:
        if pattern.search(texto_extraido):
            motivos.append(f"Conteúdo perigoso detectado no arquivo: {pattern.pattern[:60]}...")
            texto_limpo = pattern.sub("[CONTEÚDO BLOQUEADO]", texto_limpo)

    # Também aplica detecção de prompt injection no conteúdo do arquivo.
    valido_injecao, motivos_injecao, texto_limpo = validar_texto_usuario(texto_limpo)
    motivos.extend(motivos_injecao)

    return len(motivos) == 0, tuple(motivos), texto_limpo


def validar_input_completo(
    mensagem: str,
    anexos: list[tuple[str, int, str | None]],
) -> ResultadoValidacaoInput:
    """Valida mensagem + lista de anexos de uma só vez.

    Cada anexo é uma tupla: (nome_arquivo, tamanho_bytes, content_type).
    """
    motivos: list[str] = []

    # 1. Valida texto do usuário
    valido_texto, motivos_texto, texto_limpo = validar_texto_usuario(mensagem)
    motivos.extend(motivos_texto)

    # 2. Valida quantidade de anexos
    if len(anexos) > MAX_ANEXOS_POR_MENSAGEM:
        motivos.append(
            f"Máximo de {MAX_ANEXOS_POR_MENSAGEM} anexos por mensagem ({len(anexos)} enviados)."
        )

    # 3. Valida cada anexo
    nomes_seguros: list[str] = []
    for nome, tamanho, mime in anexos[:MAX_ANEXOS_POR_MENSAGEM]:
        resultado = validar_arquivo_anexo(nome, tamanho, mime)
        if resultado.seguro:
            nomes_seguros.append(nome)
        else:
            motivos.extend(resultado.motivos)

    return ResultadoValidacaoInput(
        valido=len(motivos) == 0,
        motivos=tuple(motivos),
        texto_limpo=texto_limpo or mensagem,
        anexos_seguros=tuple(nomes_seguros),
    )
