"""Configuração: tudo vem de variáveis de ambiente, com infra/.env como fallback."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file(ROOT / "infra" / ".env")

GATEWAY_URL = os.environ.get("LEONA_GATEWAY_URL", f"http://localhost:{os.environ.get('LITELLM_PORT', '4000')}/v1")
GATEWAY_KEY = os.environ.get("LEONA_GATEWAY_KEY") or os.environ.get("LITELLM_MASTER_KEY", "")
LANGFUSE_URL = os.environ.get("LEONA_LANGFUSE_URL", f"http://localhost:{os.environ.get('LANGFUSE_PORT', '3100')}")
AGENTS_DIR = ROOT / "agents"
RUNS_DIR = ROOT / "runs"
DATA_DIR = Path(os.environ.get("LEONA_DATA_DIR") or ROOT / "dados")   # projetos e conversas (ignorado pelo git)
