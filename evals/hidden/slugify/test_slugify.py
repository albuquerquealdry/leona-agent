import sys
sys.path.insert(0, ".")
import pytest
from slug import slugify

@pytest.mark.parametrize("entrada,esperado", [
    ("Olá Mundo", "ola-mundo"), ("  Muitos   espaços  ", "muitos-espacos"), ("A sacada da casa!", "a-sacada-da-casa"),
    ("--já--", "ja"), ("C++ & Rust", "c-rust"), ("ÁÉÍÓÚ çãõ", "aeiou-cao"), ("", ""), ("!!!", ""), ("Ano 2026", "ano-2026"),
])
def test_slugify(entrada, esperado):
    assert slugify(entrada) == esperado
