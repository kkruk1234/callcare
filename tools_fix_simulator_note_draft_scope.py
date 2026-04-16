from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_SCOPEFIX_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: simulate_text_call.py not found")
        return 1

    src = F.read_text(encoding="utf-8", errors="ignore")
    bak = backup(F)
    print("BACKUP:", bak)

    # 1) Replace the crashing call site inside _print_evidence:
    #    if _cc_evidence_title_ok(title, note_draft):
    # -> if _cc_evidence_title_ok(title, state):
    src2, n = re.subn(
        r"if\s+_cc_evidence_title_ok\(\s*title\s*,\s*note_draft\s*\)\s*:",
        "if _cc_evidence_title_ok(title, state):",
        src,
        count=1,
    )
    if n == 0:
        print("ERROR: could not find the crashing gate line to replace")
        F.write_text(src, encoding="utf-8")
        return 2

    # 2) Make the helper tolerate being passed `state` (not a note draft).
    #    It currently tries note_draft fields; we broaden it to also check state.
    #    We do this by renaming parameter internally via a minimal safe injection:
    #    In _cc_terms_from_working_dx(note_draft): add checks for state-like attrs.

    # Find function def line
    m = re.search(r"def\s+_cc_terms_from_working_dx\(\s*note_draft\s*\)\s*:", src2)
    if not m:
        print("WARN: could not find _cc_terms_from_working_dx(note_draft); continuing (gate line fixed)")
        F.write_text(src2, encoding="utf-8")
        return 0

    insert_at = m.end()

    inject = """
    # Allow passing CallState as the context object too
    # Try state.working_diagnosis / state.pathway_label / state.pathway_id if present.
"""

    # Insert just after def line (first line in function body)
    # We locate the next newline after def and insert there
    nl = src2.find("\n", insert_at)
    if nl != -1:
        src2 = src2[:nl+1] + inject + src2[nl+1:]

    # Now, inside the function, add state attribute checks by replacing the first block that reads wd.
    # We search for the first occurrence of:
    # wd = ""
    # if note_draft is not None:
    #   ...
    # and extend with state-like handling.

    pattern = r"wd\s*=\s*\"\"\s*\n\s*if\s+note_draft\s+is\s+not\s+None\s*:\s*\n"
    if re.search(pattern, src2):
        src2 = re.sub(
            pattern,
            'wd = ""\n    if note_draft is not None:\n',
            src2,
            count=1
        )
        # After the existing note_draft handling, add a fallback for state-like objects.
        # We'll insert after the first "if wd:" return check block is NOT trivial to locate safely;
        # instead we add a simple fallback just before "if wd:" line.
        src2 = re.sub(
            r"\n\s*if\s+wd\s*:\s*\n\s*return\s+_cc_split_terms\(wd\)\s*\n",
            "\n    if wd:\n        return _cc_split_terms(wd)\n\n    # state-like fallback\n    try:\n        wd2 = str(getattr(note_draft, 'working_diagnosis', '') or getattr(note_draft, 'diagnosis', '') or '').strip()\n        if wd2:\n            return _cc_split_terms(wd2)\n    except Exception:\n        pass\n    try:\n        wd3 = str(getattr(note_draft, 'working_diagnosis', '') or getattr(note_draft, 'pathway_label', '') or getattr(note_draft, 'pathway_id', '') or '').strip()\n        if wd3:\n            return _cc_split_terms(wd3)\n    except Exception:\n        pass\n",
            src2,
            count=1
        )
    # Even if the fallback insertion didn't match perfectly, the gate line fix is the critical piece.

    F.write_text(src2, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
