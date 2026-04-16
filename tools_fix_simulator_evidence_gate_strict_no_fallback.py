from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_STRICT_NO_FALLBACK"

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: simulate_text_call.py not found")
        return 1

    src = F.read_text(encoding="utf-8", errors="ignore")
    bak = backup(F)
    print("BACKUP:", bak)

    # We patch the helper functions by replacing their bodies if they exist.
    # Look for _cc_terms_from_note_text and _cc_evidence_title_ok.
    if "_cc_terms_from_note_text" not in src or "_cc_evidence_title_ok" not in src:
        print("ERROR: Could not find existing _cc_terms_from_note_text/_cc_evidence_title_ok helpers. (Patches v2-v5 may not be present.)")
        return 2

    # Replace _cc_terms_from_note_text(...) function content
    src2, n1 = re.subn(
        r"def\s+_cc_terms_from_note_text\s*\(\s*note_text\s*:\s*str\s*\)\s*:\s*\n(?:[ \t].*\n)+",
        """def _cc_terms_from_note_text(note_text: str):
    txt = note_text or ""
    if not txt.strip():
        return []

    # 1) Prefer explicit diagnosis/assessment lines that often contain the working dx
    # Support formats: "A: ...", "Assessment: ...", "Diagnosis: ..."
    for pat in [
        r"^A\\s*:\\s*(.+)$",
        r"^(Assessment|Diagnosis)\\s*:\\s*(.+)$",
        r"^(Assessment)\\s*$\\n^(.+)$",  # rare two-line
    ]:
        m = re.search(pat, txt, flags=re.IGNORECASE | re.MULTILINE)
        if m:
            dx_line = m.group(1) if pat.startswith("^A") else (m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1))
            dx_line = (dx_line or "").strip()
            if dx_line:
                return _cc_split_terms(dx_line)

    # 2) Fallback: find any phrase with parentheses like "x (y)"
    m = re.search(r"([A-Za-z][A-Za-z\\s\\-]{6,120}\\([A-Za-z][A-Za-z\\s\\-]{3,120}\\))", txt)
    if m:
        return _cc_split_terms(m.group(1))

    return []
""",
        src,
        count=1,
        flags=re.MULTILINE
    )
    if n1 == 0:
        print("ERROR: Could not patch _cc_terms_from_note_text (pattern mismatch).")
        return 3

    # Replace _cc_evidence_title_ok(...) function content to be STRICT: if no terms => False
    src3, n2 = re.subn(
        r"def\s+_cc_evidence_title_ok\s*\(\s*title\s*:\s*str\s*,\s*note_text\s*:\s*str\s*\)\s*->\s*bool\s*:\s*\n(?:[ \t].*\n)+",
        """def _cc_evidence_title_ok(title: str, note_text: str) -> bool:
    terms = _cc_terms_from_note_text(note_text)
    if not terms:
        # STRICT: if we cannot determine dx terms, do NOT print anything
        return False
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
""",
        src2,
        count=1,
        flags=re.MULTILINE
    )
    if n2 == 0:
        # Some earlier patches used no return annotation; handle that too
        src3, n2b = re.subn(
            r"def\s+_cc_evidence_title_ok\s*\(\s*title\s*:\s*str\s*,\s*note_text\s*:\s*str\s*\)\s*:\s*\n(?:[ \t].*\n)+",
            """def _cc_evidence_title_ok(title: str, note_text: str) -> bool:
    terms = _cc_terms_from_note_text(note_text)
    if not terms:
        return False
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
""",
            src2,
            count=1,
            flags=re.MULTILINE
        )
        if n2b == 0:
            print("ERROR: Could not patch _cc_evidence_title_ok (pattern mismatch).")
            return 4
        src3 = src3

    # Add a marker so we can detect this version later
    if MARK not in src3:
        src3 = src3 + f"\n# {MARK}\n"

    F.write_text(src3, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
