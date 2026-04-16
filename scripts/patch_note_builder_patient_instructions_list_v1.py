from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/note_builder.py")

def backup(p: Path) -> None:
    dst = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, dst)
    print(f"Backed up: {p} -> {dst}")

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/note_builder.py")

    backup(P)
    t = P.read_text(encoding="utf-8")

    if "CALLCARE_PATIENT_INSTRUCTIONS_LIST_V1" not in t:
        # Insert coercer near _cc_text if present, else near cleanup header
        ins_at = None
        m = re.search(r"def _cc_text\(x\) -> str:", t)
        if m:
            ins_at = m.end()
        else:
            m2 = re.search(r"CALLCARE_OUTPUT_CLEANUP_V1.*?\n", t)
            if m2:
                ins_at = m2.end()
        if ins_at is None:
            raise SystemExit("Could not find insertion point for list coercer.")

        block = """

# CALLCARE_PATIENT_INSTRUCTIONS_LIST_V1
def _cc_list(x) -> list[str]:
    \"\"\"Coerce instructions into list[str] (NoteDraft expects a list).\"\"\"
    if x is None:
        return []
    if isinstance(x, list):
        return [str(i).strip() for i in x if str(i).strip() != ""]
    if isinstance(x, str):
        # split on lines for safety
        return [ln.strip() for ln in x.splitlines() if ln.strip() != ""]
    return [str(x).strip()] if str(x).strip() else []
"""
        t = t[:ins_at] + block + t[ins_at:]

    # Replace _cc_cleanup_patient_instructions to return list[str]
    # We do a targeted patch: locate the def line, then rewrite function body minimally.
    pat = re.compile(r"def _cc_cleanup_patient_instructions\(instr: str, state\) -> str:\n(?:.*\n){0,80}?\n", re.M)
    m = pat.search(t)
    if not m:
        raise SystemExit("Could not find _cc_cleanup_patient_instructions function to patch.")

    # Safer: replace only the signature line and first few lines if they exist.
    # We'll fully replace the function with a new one.
    new_func = r'''
def _cc_cleanup_patient_instructions(instr: str, state) -> list[str]:
    instr_list = _cc_list(instr)
    sx = _cc_sx(state)
    renal = _cc_has_renal(sx)
    cleaned: list[str] = []
    for ln in instr_list:
        # remove ibuprofen/NSAID suggestion lines if renal disease
        if renal and _re.search(r"\b(ibuprofen|advil|naproxen|aleve|nsaid)\b", ln, flags=_re.I):
            continue
        ln2 = _cc_cleanup_physician_review_phrases(str(ln))
        if ln2.strip():
            cleaned.append(ln2.strip())
    return cleaned
'''.lstrip("\n")

    # Find exact bounds of current function by searching from its def to the next def at column 0
    start = t.find("def _cc_cleanup_patient_instructions")
    if start < 0:
        raise SystemExit("Could not locate start of _cc_cleanup_patient_instructions.")
    rest = t[start:]
    mnext = re.search(r"^\s*def\s+_cc_hide_clinician_questions", rest, flags=re.M)
    if not mnext:
        raise SystemExit("Could not locate next function boundary after _cc_cleanup_patient_instructions.")
    end = start + mnext.start()

    t = t[:start] + new_func + "\n" + t[end:]

    # Update the injection line near NoteDraft return:
    # patient_instructions = _cc_cleanup_patient_instructions(patient_instructions, state)
    t = re.sub(
        r'patient_instructions\s*=\s*_cc_cleanup_patient_instructions\(\s*patient_instructions\s*,\s*state\s*\)\s*\n',
        'patient_instructions = _cc_cleanup_patient_instructions(patient_instructions, state)\n',
        t,
        count=1
    )

    P.write_text(t, encoding="utf-8")
    print("Patched note_builder.py: patient_instructions cleanup now returns list[str] (NoteDraft-compatible).")

if __name__ == "__main__":
    main()
