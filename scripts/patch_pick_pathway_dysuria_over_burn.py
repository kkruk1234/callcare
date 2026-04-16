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

    if "CALLCARE_DYSURIA_BURN_WORD_GUARD_V1" in t:
        print("Already patched (guard present). No changes.")
        return

    # Anchor: right after the pneumonia guards you showed in your snippet.
    anchor = r'return \{"id": "pneumonia_possible", "score": 999\}\n'
    hits = list(re.finditer(anchor, t))
    if len(hits) < 2:
        raise SystemExit("Could not find expected pneumonia return anchors (need 2). Won't patch.")

    insert_at = hits[1].end()  # after the second pneumonia_possible return

    block = """
    # --- CALLCARE_DYSURIA_BURN_WORD_GUARD_V1 ---
    # Prevent misrouting urinary dysuria complaints to burn pathways due to the word "burn/burning".
    # Examples: "it burns when I pee", "burning when I urinate", "burning with urination".
    if (("pee" in chief_l) or ("urinat" in chief_l) or ("urine" in chief_l)) and (("burn" in chief_l) or ("sting" in chief_l) or ("pain" in chief_l)):
        return {"id": "dysuria_uti", "score": 999}
    if ("burning when i pee" in chief_l) or ("burns when i pee" in chief_l) or ("burning when i urinate" in chief_l) or ("burning with urination" in chief_l):
        return {"id": "dysuria_uti", "score": 999}

""".lstrip("\n")

    t2 = t[:insert_at] + block + t[insert_at:]
    P.write_text(t2, encoding="utf-8")
    print("Patched _pick_pathway() to prefer dysuria_uti over burn-word collisions.")

if __name__ == "__main__":
    main()
