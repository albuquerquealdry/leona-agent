"""Mini biblioteca usada como alvo dos agentes (tem um bug de propósito)."""


def word_count(text: str) -> int:
    """Conta palavras separadas por espaço."""
    return len(text.split(" "))
