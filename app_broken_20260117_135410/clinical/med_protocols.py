
from __future__ import annotations
from pathlib import Path
from typing import Dict

PROTOCOL_DIR = Path("data/protocols/meds")

def load_protocol_text(pathway_id: str) -> str:
    """
    Load clinician-facing medication/dosing protocol text for a pathway.
    We treat the file as plain text (YAML-ish) and inject it verbatim into the clinician note prompt.
    """
    fp = PROTOCOL_DIR / f"{pathway_id}.yaml"
    if not fp.exists():
        return ""
    return fp.read_text(encoding="utf-8", errors="ignore").strip()
