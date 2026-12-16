import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from textutils import is_palindrome, word_count


def test_frase_simples():
    assert word_count("olá mundo") == 2


def test_espacos_multiplos():
    assert word_count("olá    mundo") == 2


def test_string_vazia():
    assert word_count("") == 0


def test_so_espacos():
    assert word_count("   ") == 0


def test_is_palindrome_basico():
    assert is_palindrome("A sacada da casa") is True
    assert is_palindrome("arara") is True
    assert is_palindrome("socorram me subi no onibus em marrocos") is True


def test_is_palindrome_com_acentos_e_pontuacao():
    assert is_palindrome("A man, a plan, a canal: Panama") is True
    assert is_palindrome("Anotaram a maratona") is True
    assert is_palindrome("Roma é amor") is True


def test_is_palindrome_nao_palindromo():
    assert is_palindrome("python") is False
    assert is_palindrome("olá mundo") is False


def test_is_palindrome_vazio_ou_pontuacao():
    assert is_palindrome("") is True
    assert is_palindrome("   ") is True
    assert is_palindrome(".,!?:;") is True
