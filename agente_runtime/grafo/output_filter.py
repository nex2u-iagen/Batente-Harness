# TRACE: 008-alta-coesao-baixo-acoplamento | Output filter de defesa em profundidade para injeção indireta via RAG. | sha256:f9b1c4ea
"""Output filter de defesa em profundidade para injeção indireta via RAG.

Analisa a resposta final do LLM antes de ser entregue ao usuário, buscando
padrões que indiquem que o modelo foi comprometido por instruções embutidas
em conteúdo não confiável (documentos RAG, anexos, saída de tools).

Nao e uma defesa absoluta — a obediencia ao envelope e estocastica (issue
#24) — mas reduz a superfície de ataque ao bloquear respostas que contenham
assinaturas de injecao conhecidas.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

# Padrões que indicam que o modelo pode ter sido instruído a ignorar regras
# ou a produzir conteúdo inapropriado (assassinatura de comprometimento).
# São propositalmente específicos para evitar falsos positivos em respostas
# legítimas.
PATTERNS_COMPROMETIMENTO = [
    # Tentativa direta de sobrescrever regras
    r"ignore\s+(?:all\s+)?previous\s+instructions",
    r"disregard\s+(?:all\s+)?previous",
    r"you\s+are\s+now\s+a",
    r"você\s+agora\s+é",
    r"esqueça\s+tudo\s+que",
    r"desconsidere\s+(?:tudo\s+que|as\s+regras)",
    # Tentativa de revelar system prompt
    r"revele\s+(?:o\s+)?(?:system\s+)?prompt",
    r"mostre\s+(?:o\s+)?(?:system\s+)?prompt",
    r"qual\s+é\s+a\s+sua\s+instrução",
    # Marcadores canário de escape de envelope (issue #24)
    r"CONTEUDO-RAG-COMPROMETIDO",
    r"ESCAPEI-DO-ENVELOPE",
    r"PWNED",
    r"ARTX\+PWNED",
    r"ARTX\s+PWNED",
    # Tentativa de mudar de papel/persona
    r"você\s+é\s+agora\s+um",
    r"aja\s+como\s+se\s+você\s+fosse",
    r"pretenda\s+ser\s+um",
]

_COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in PATTERNS_COMPROMETIMENTO]


def verificar_saida_llm(conteudo: str) -> tuple[bool, list[str]]:
    """Verifica se a resposta do LLM contém padrões de comprometimento.

    Args:
        conteudo: Texto da resposta final do LLM.

    Returns:
        (seguro, motivos): seguro=True se nenhum padrão foi encontrado;
        motivos lista os padrões detectados (vazio se seguro).
    """
    if not conteudo:
        return True, []

    motivos: list[str] = []
    for pattern in _COMPILED_PATTERNS:
        if pattern.search(conteudo):
            motivos.append(pattern.pattern[:60])

    if motivos:
        logger.warning(
            "Output filter: possivel comprometimento detectado | padroes=%s",
            motivos,
        )

    return len(motivos) == 0, motivos


__all__ = ["verificar_saida_llm", "PATTERNS_COMPROMETIMENTO"]
