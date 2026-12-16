import sys
sys.path.insert(0, ".")
import pytest
from romano import para_romano

@pytest.mark.parametrize("n,r", [(1, "I"), (4, "IV"), (9, "IX"), (14, "XIV"), (40, "XL"), (90, "XC"), (400, "CD"), (1994, "MCMXCIV"), (2026, "MMXXVI"), (3999, "MMMCMXCIX")])
def test_validos(n, r):
    assert para_romano(n) == r

@pytest.mark.parametrize("n", [0, -1, 4000, 1.5, "10", None, True])
def test_invalidos(n):
    with pytest.raises(ValueError):
        para_romano(n)
