from __future__ import annotations
import time
from pathlib import Path

F = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_HYDRATE_PATHWAY_ID_FROM_SYMPTOMS_V1"

def backup(path: Path) -> Path:
    ts=time.strftime("%Y%m%d_%H%M%S")
    bak=path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: note_builder.py not found")
        return 1

    s = F.read_text(encoding="utf-8", errors="ignore")
    if MARK in s:
        print("Already patched; no changes.")
        return 0

    bpos = s.find("def build_note")
    if bpos == -1:
        print("ERROR: could not find 'def build_note'")
        return 2

    # Insert early in build_note: right after function line (next newline)
    header_end = s.find("\n", bpos)
    if header_end == -1:
        print("ERROR: unexpected EOF after build_note header")
        return 3
    insert_pos = header_end + 1

    # Determine indent (assume 4 spaces inside build_note)
    indent = " " * 4

    bak = backup(F)
    print("BACKUP:", bak)

    inject = f"""{indent}# {MARK}
{indent}# Ensure we have a pathway_id/working_diagnosis available at note-build time.
{indent}try:
{indent}    pid = getattr(state, "pathway_id", None)
{indent}    if not pid:
{indent}        sx = getattr(state, "symptoms", None) or {{}}
{indent}        pw = None
{indent}        try:
{indent}            pw = sx.get("_pathway")
{indent}        except Exception:
{indent}            pw = None
{indent}        if isinstance(pw, dict):
{indent}            pid = pw.get("id") or pw.get("pathway_id") or pid
{indent}    if pid:
{indent}        try: state.pathway_id = str(pid)
{indent}        except Exception: pass
{indent}        try:
{indent}            if not getattr(state, "working_diagnosis", None):
{indent}                state.working_diagnosis = str(pid).replace("_"," ")
{indent}        except Exception:
{indent}            pass
{indent}except Exception:
{indent}    pass

"""

    s2 = s[:insert_pos] + inject + s[insert_pos:]
    F.write_text(s2, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
