from pathlib import Path
import shutil
import time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

def backup(p):
    b = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, b)
    print(f"Backed up: {p} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("state_machine.py not found")

    txt = P.read_text(encoding="utf-8")

    needle = "def _pick_pathway("
    idx = txt.find(needle)
    if idx == -1:
        raise SystemExit("_pick_pathway not found")

    start = txt.find(":", idx)
    insert_point = start + 1

    guard = """
    # --- CALLCARE_RAG_HARD_CUTOVER_V1 ---
    import os
    if os.getenv("CALLCARE_RAG_MODE", "1") == "1":
        return {"id": "rag_intake", "score": 999}
    # --- END CALLCARE_RAG_HARD_CUTOVER_V1 ---
"""

    if "CALLCARE_RAG_HARD_CUTOVER_V1" in txt:
        print("RAG hard cutover already present — no changes.")
        return

    backup(P)
    txt = txt[:insert_point] + guard + txt[insert_point:]
    P.write_text(txt, encoding="utf-8")
    print("Applied RAG hard cutover to _pick_pathway().")

if __name__ == "__main__":
    main()
