import sys
sys.path.insert(0, ".")
import pytest
from duracao import parse_duration

@pytest.mark.parametrize("t,s", [("1h30m15s", 5415), ("90s", 90), ("2h", 7200), ("45m10s", 2710), ("0s", 0), ("1h1s", 3601)])
def test_validos(t, s):
    assert parse_duration(t) == s

@pytest.mark.parametrize("t", ["", "10", "5x", "5s1h", "1h2h", "h", "1h 30m", "-5s", "1.5h"])
def test_invalidos(t):
    with pytest.raises(ValueError):
        parse_duration(t)
