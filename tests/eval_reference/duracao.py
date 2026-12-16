import re

_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$")


def parse_duration(texto: str) -> int:
    m = _RE.match(texto or "")
    if not texto or not m:
        raise ValueError(f"duração inválida: {texto!r}")
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s
