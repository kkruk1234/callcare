from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

START = "# --- CALLCARE_STORE_ALLERGIES_IN_ANSWERS_V1 ---"
END = "# --- END CALLCARE_STORE_ALLERGIES_IN_ANSWERS_V1 ---"

def backup(p: Path) -> None:
    dst = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, dst)
    print(f"Backed up: {p} -> {dst}")

def remove_bad_block(txt: str) -> str:
    # Remove any previously inserted block anywhere (safe if only appears once)
    pat = re.compile(rf"\n?\s*{re.escape(START)}.*?{re.escape(END)}\s*\n?", re.S)
    new, n = pat.subn("\n", txt)
    print(f"Removed existing allergy block occurrences: {n}")
    return new

def insert_into_process_answer(txt: str) -> str:
    lines = txt.splitlines()

    # Locate def process_answer
    proc_idx = None
    for i, ln in enumerate(lines):
        if re.match(r"^\s*def\s+process_answer\s*\(", ln):
            proc_idx = i
            break
    if proc_idx is None:
        raise SystemExit("Could not find def process_answer(...).")

    # Within process_answer, find the ALLERGIES stage if-block AFTER proc_idx
    allergies_idx = None
    for i in range(proc_idx, len(lines)):
        if lines[i].strip() == 'if state.stage == "ALLERGIES":':
            allergies_idx = i
            break
    if allergies_idx is None:
        raise SystemExit('Could not find ALLERGIES block inside process_answer.')

    # Determine indentation of the if-line and the inside block
    indent = re.match(r"^(\s*)", lines[allergies_idx]).group(1)
    ins_indent = indent + " " * 4

    block = [
        ins_indent + START,
        ins_indent + "# Persist allergy answer into structured answers so it survives into ReviewPacket.answers",
        ins_indent + "ans = state.symptoms.get('_answers') or {}",
        ins_indent + "if not isinstance(ans, dict):",
        ins_indent + "    ans = {}",
        ins_indent + "raw_allergy = (text or '').strip()",
        ins_indent + "raw_allergy_l = raw_allergy.lower().strip()",
        ins_indent + "if raw_allergy_l in ('no','none','nope','n'):",
        ins_indent + "    ans['allergies'] = 'none'",
        ins_indent + "else:",
        ins_indent + "    ans['allergies'] = raw_allergy",
        ins_indent + "state.symptoms['_answers'] = ans",
        ins_indent + "# Keep convenient copies for older codepaths",
        ins_indent + "state.symptoms['allergies'] = ans.get('allergies')",
        ins_indent + "try:",
        ins_indent + "    state.allergies = ans.get('allergies')",
        ins_indent + "except Exception:",
        ins_indent + "    pass",
        ins_indent + END,
        "",
    ]

    # Insert immediately after the ALLERGIES if-line
    lines[allergies_idx+1:allergies_idx+1] = block
    return "\n".join(lines) + "\n"

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/state_machine.py")

    backup(P)
    txt = P.read_text(encoding="utf-8")

    # 1) Remove the bad insertion (likely in next_prompt)
    txt = remove_bad_block(txt)

    # 2) Insert into process_answer ALLERGIES block
    txt = insert_into_process_answer(txt)

    P.write_text(txt, encoding="utf-8")
    print("Patched state_machine.py: allergy block now lives in process_answer/ALLERGIES (correct).")

if __name__ == "__main__":
    main()
