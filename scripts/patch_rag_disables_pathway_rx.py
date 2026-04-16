from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

def backup(p: Path) -> None:
    dst = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, dst)
    print(f"Backed up: {p} -> {dst}")

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/state_machine.py")

    backup(P)
    t = P.read_text(encoding="utf-8")

    if "CALLCARE_RAG_DISABLES_PATHWAY_RX_V1" in t:
        print("Already patched. No changes.")
        return

    # Find our previously inserted RAG block inside ALLERGIES stage.
    # We anchor on: artifacts = build_plan(
    m = re.search(r"artifacts\s*=\s*build_plan\(\n", t)
    if not m:
        raise SystemExit("Could not find artifacts = build_plan( block. Did prior RAG patch apply?")

    # Insert AFTER we store state.symptoms['_rag'] (right after the evidence list block).
    # Anchor on: state.symptoms["_rag"] = {
    m2 = re.search(r'state\.symptoms\["_rag"\]\s*=\s*\{', t)
    if not m2:
        raise SystemExit('Could not find state.symptoms["_rag"] assignment to anchor insertion.')

    # Find end of that assignment block by locating the line that sets _rag_built True
    m3 = re.search(r'state\.symptoms\["_rag_built"\]\s*=\s*True', t)
    if not m3:
        raise SystemExit('Could not find state.symptoms["_rag_built"] = True anchor.')

    insert_at = m3.start()

    injection = r'''
                # --- CALLCARE_RAG_DISABLES_PATHWAY_RX_V1 ---
                # SAFETY: When RAG intake is active, do not allow pathway-driven medication protocols to fire.
                # We keep the original router result for fallback/reference, but force a neutral pathway id.
                state.symptoms["_pathway_fallback"] = state.symptoms.get("_pathway") or {}
                state.symptoms["_pathway"] = {"id": "rag_intake", "score": 999}
                # --- END CALLCARE_RAG_DISABLES_PATHWAY_RX_V1 ---

'''.lstrip("\n")

    t2 = t[:insert_at] + injection + t[insert_at:]
    P.write_text(t2, encoding="utf-8")
    print("Patched state_machine.py: RAG mode now forces _pathway='rag_intake' to prevent unsafe pathway meds.")

if __name__ == "__main__":
    main()
