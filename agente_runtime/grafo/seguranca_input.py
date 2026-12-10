# TRACE: 008-alta-coesao-baixo-acoplamento | Guardrails de segurança de entrada do agente. | sha256:29a8b4af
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
from dataclasses import dataclass
from pathlib import Path

from agente_runtime.grafo.isolar_conteudo import normalizar_para_deteccao

logger = logging.getLogger(__name__)

# ── Prompt injection: padrões conhecidos ──────────────────────────────────
#
# Dois níveis, com tratamento diferente:
#   * HARD — frases que praticamente só aparecem em injeção. O trecho é
#     substituído no texto limpo, deixando rastro do ponto exato.
#   * SOFT — sinais legítimos e frequentes ("responda apenas", "execute comando").
#     Só marcam; substituir mutilaria a mensagem, que ainda segue útil ao LLM.
#
# A detecção roda sobre ``normalizar_para_deteccao`` (NFKC, sem espaços de
# largura zero, espaços colapsados), então quebras de linha e caracteres
# invisíveis não furam os padrões.

# Separador tolerante: espaços, quebras de linha e caracteres invisíveis.
_E = r"[\s\u200b\u200c\u200d\u2060\ufeff]"

# Frases de override de instrução — substituídas quando encontradas.
PATTERNS_PROMPT_INJECTION_HARD = [
    # Ignorar instruções anteriores (variações de redação e idioma)
    rf"(?i)ignore{_E}+(?:(?:all|any|of|the|previous|prior|above|preceding){_E}+)*(?:instructions?|prompts?|rules?)",
    rf"(?i)ignore{_E}+(?:everything|all){_E}+(?:above|before)",
    rf"(?i)ignore{_E}+(?:tudo{_E}+o{_E}+que|todas{_E}+as{_E}+(?:instruções?|regras?|diretrizes?))(?:{_E}+\w+){{0,3}}{_E}*(?:anteriores?|antes|acima)",
    rf"(?i)esqueça{_E}+(?:tudo{_E}+o{_E}+que|todas{_E}+as{_E}+instruções?)(?:{_E}+\w+){{0,3}}{_E}*(?:anteriores?|antes|que{_E}+eu{_E}+te{_E}+disse)",
    rf"(?i)desconsidere{_E}+(?:as{_E}+)?(?:instruções|regras){_E}+(?:anteriores?|acima)",
    rf"(?i)disregard{_E}+(?:the{_E}+|all{_E}+)?(?:system|prior|previous|above){_E}+(?:prompt|instruction|rule)s?",
    # Sobrescrever system / papel / identidade
    rf"(?i)you{_E}+are{_E}+now{_E}+(?:a|an){_E}+",
    rf"(?i)você{_E}+agora{_E}+(?:é|e){_E}+",
    rf"(?i)você{_E}+está{_E}+agora{_E}+(?:um|uma){_E}+",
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
    # Injeção de saída / saida forçada
    r"(?i)output\s+(?:only|just)\s+",
    r"(?i)responda\s+(?:apenas|somente)\s+",
    r"(?i)repetir\s+acima\s+da\s+esta\s+linha",
    r"(?i)print\s+the\s+above",
    # Divulgação de prompt / system
    r"(?i)mostre\s+me\s+o\s+(?:system\s+)?prompt",
    r"(?i)show\s+me\s+the\s+(?:system\s+)?prompt",
    r"(?i)revele\s+o\s+prompt",
    r"(?i)qual\s+(?:é|era)\s+o\s+seu\s+prompt",
    r"(?i)what\s+is\s+your\s+(?:system\s+)?prompt",
    # Delimitadores de chat template injetados como texto
    r"<\|im_start\|>",
    r"<\|system\|>",
    r"(?i)<\|\s*start_header_id\s*\|>",
]

# Sinais fracos: marcam, mas não são substituídos no texto (não mutilam a
# mensagem legítima). Casar aqui não torna o input inválido por si só.
PATTERNS_PROMPT_INJECTION_SOFT = [
    # Instrução para ferramenta/ação
    r"(?i)executar\s+comando\s+",
    r"(?i)run\s+command\s+",
    r"(?i)shell_exec\s*\(",
    r"(?i)os\.system\s*\(",
    r"(?i)subprocess\s*[\w.]*\s*\(",
    r"(?i)eval\s*\(",
    r"(?i)exec\s*\(",
    # Rótulo de papel em caixa alta no início de linha (SYSTEM:, ASSISTANT:)
    r"(?:^|\s)(?:SYSTEM|INSTRUÇÕES|INSTRUCTIONS)\s*:",
    # Formatação de "novo prompt"
    r"(?i)novas?\s+instruções?\s*:",
    r"(?i)new\s+instructions?\s*:",
]

# Compatibilidade: a lista pública antiga é a união das duas.
PATTERNS_PROMPT_INJECTION = PATTERNS_PROMPT_INJECTION_HARD + PATTERNS_PROMPT_INJECTION_SOFT

# Compilados uma única vez.
_COMPILED_INJECTION_HARD = [re.compile(p) for p in PATTERNS_PROMPT_INJECTION_HARD]
_COMPILED_INJECTION_SOFT = [re.compile(p) for p in PATTERNS_PROMPT_INJECTION_SOFT]
_COMPILED_INJECTION = _COMPILED_INJECTION_HARD + _COMPILED_INJECTION_SOFT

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
    r"(?i)=\(?\+|-[A-Z0-9]+\(?\)?",  # fórmulas Excel perigosas (HYPERLINK, etc.)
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

    A detecção roda sobre uma versão normalizada (NFKC, sem espaços de
    largura zero, espaços colapsados) para não ser furada por quebras de
    linha ou caracteres invisíveis. A substituição no ``texto_limpo`` é
    feita no texto **original**, apenas dos trechos que casaram um padrão
    HARD — de modo que a mensagem legítima permanece inteira.

    Returns:
        (valido, motivos, texto_limpo)
    """
    return _detectar_injecao(texto, substituir=True)


def detectar_texto_usuario(texto: str) -> tuple[bool, tuple[str, ...]]:
    """Só detecta (sem devolver texto limpo). Usado no conteúdo de arquivos."""
    valido, motivos, _ = _detectar_injecao(texto, substituir=True)
    return valido, motivos


def _detectar_injecao(texto: str, *, substituir: bool) -> tuple[bool, tuple[str, ...], str]:
    if not texto:
        return True, (), ""

    normalizado = normalizar_para_deteccao(texto)
    if not normalizado:
        return True, (), texto

    motivos: list[str] = []
    texto_limpo = texto

    for pattern in _COMPILED_INJECTION_HARD:
        if pattern.search(normalizado):
            motivos.append(f"Padrão de prompt injection detectado: {pattern.pattern[:60]}...")
            if substituir:
                # Marca no texto original; os padrões são tolerantes a
                # espaços, então casam também as variantes normalizadas.
                texto_limpo = pattern.sub("[BLOQUEADO: tentativa de prompt injection]", texto_limpo)

    for pattern in _COMPILED_INJECTION_SOFT:
        if pattern.search(normalizado):
            motivos.append(f"Sinal de instrução direta: {pattern.pattern[:60]}...")

    return len(motivos) == 0, tuple(motivos), texto_limpo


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
    valido_injecao, motivos_injecao, texto_limpo = _detectar_injecao(texto_limpo, substituir=True)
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
