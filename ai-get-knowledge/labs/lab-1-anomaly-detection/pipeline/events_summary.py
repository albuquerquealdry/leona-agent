"""Resume o events.jsonl: quantas falhas completas por tipo e split, e o tempo coberto.

Uso: python3 events_summary.py [caminho/events.jsonl]
"""
import json
import sys
from collections import Counter
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / "data" / "events" / "events.jsonl"


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def completed_faults(events: list[dict]) -> list[dict]:
    """Une start+end pelo id. Ignora falhas sem end ou abortadas."""
    ends = {e["id"]: e for e in events if e["event"] == "end"}
    faults = []
    for e in events:
        end = ends.get(e["id"]) if e["event"] == "start" else None
        if end and end["reason"] == "completed":
            faults.append({**e, "start_ts": e["ts"], "end_ts": end["ts"]})
    return faults


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    faults = completed_faults(load(path))
    by = Counter((f["split"], f["type"]) for f in faults)
    print(f"{'split':<6} {'tipo':<12} {'falhas':>6}")
    for (split, t), n in sorted(by.items()):
        print(f"{split:<6} {t:<12} {n:>6}")
    total_s = sum(f["end_ts"] - f["start_ts"] for f in faults)
    print(f"\ntotal: {len(faults)} falhas, {total_s / 3600:.1f} h de anomalia")
