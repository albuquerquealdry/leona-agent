import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from textutils import word_count


def test_frase_simples():
    assert word_count("olá mundo") == 2


def test_espacos_multiplos():
    assert word_count("olá    mundo") == 2


def test_string_vazia():
    assert word_count("") == 0


def test_so_espacos():
    assert word_count("   ") == 0
