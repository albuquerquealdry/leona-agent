"""Mini biblioteca usada como alvo dos agentes (tem um bug de propósito)."""

import unicodedata


def word_count(text: str) -> int:
    """Conta palavras separadas por espaço."""
    if not text.strip():
        return 0
    return len([w for w in text.split(" ") if w])


def is_palindrome(text: str) -> bool:
    """Verifica se o texto é um palíndromo, ignorando maiúsculas, acentos, espaços e pontuação."""
    if not isinstance(text, str):
        return False
    # Normaliza para remover acentos (NFD e filtra caracteres Nonspacing Mark)
    nfkd_form = unicodedata.normalize("NFD", text)
    normalized = "".join([c for c in nfkd_form if unicodedata.category(c) != "Mn"])
    # Converte para minúsculas e mantém apenas caracteres alfanuméricos
    cleaned = "".join([c.lower() for c in normalized if c.isalnum()])
    if not cleaned:
        return True
    return cleaned == cleaned[::-1]
