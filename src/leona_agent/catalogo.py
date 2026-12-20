"""Catálogo de gatos prontos (templates/gatos.yaml): modelos, jeitos e regras para criar um gato sem escrever muito."""
import yaml

from .config import ROOT

CATALOG = ROOT / "templates" / "gatos.yaml"


def load() -> dict:
    data = yaml.safe_load(CATALOG.read_text()) if CATALOG.exists() else {}
    return {"nomes": data.get("nomes") or [], "jeitos": data.get("jeitos") or [], "regras": data.get("regras") or [],
            "modelos": data.get("modelos") or []}
