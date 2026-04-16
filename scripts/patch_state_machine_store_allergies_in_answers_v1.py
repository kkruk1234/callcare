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
    lines = P.read_text(encoding="utf-8").splitlines()

    # Find the ALLERGIES stage block inside process_answer
    idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == 'if state.stage == "ALLERGIES":':
            idx = i
            break
    if idx is None:
        raise SystemExit('Could not find: if state.stage == "ALLERGIES":')

    # We will insert storage immediately after the if-line, before existing logic
    # Determine indentation
    indent = re.match(r"^(\s*)", lines[idx]).group(1)
    ins_indent = indent + " " * 4

    # Guard: don't apply twice
    window = "\n".join(lines[idx: min(len(lines), idx+40)])
    if "CALLCARE_STORE_ALLERGIES_IN_ANSWERS_V1" in window:
        print("Already patched. No changes.")
        return

    insert = [
        ins_indent + "# --- CALLCARE_STORE_ALLERGIES_IN_ANSWERS_V1 ---",
        ins_indent + "# Persist allergy answer into structured answers so it survives into ReviewPacket.answers",
        ins_indent + 'ans = state.symptoms.get("_answers") or {}',
        ins_indent + "if not isinstance(ans, dict):",
        ins_indent + "    ans = {}",
        ins_indent + "raw_allergy = (text or '').strip()",
        ins_indent + "raw_allergy_l = raw_allergy.lower().strip()",
        ins_indent + "if raw_allergy_l in ('no','none','nope','n'):",
        ins_indent + "    ans['allergies'] = 'none'",
        ins_indent + "else:",
        ins_indent + "    ans['allergies'] = raw_allergy",
        ins_indent + "state.symptoms['_answers'] = ans",
        ins_indent + "# Also keep a convenient copy on symptoms/state for any older codepaths",
        ins_indent + "state.symptoms['allergies'] = ans.get('allergies')",
        ins_indent + "try:",
        ins_indent + "    state.allergies = ans.get('allergies')",
        ins_indent + "except Exception:",
        ins_indent + "    pass",
        ins_indent + "# --- END CALLCARE_STORE_ALLERGIES_IN_ANSWERS_V1 ---",
        "",
    ]

    # Insert right after the ALLERGIES if-line
    lines[idx+1:idx+1] = insert

    P.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Patched state_machine.py: ALLERGIES now stored in _answers['allergies'].")

if __name__ == "__main__":
    main()
