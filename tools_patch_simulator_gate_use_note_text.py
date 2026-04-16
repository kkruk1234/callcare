from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_GATE_USE_NOTE_TEXT"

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
    if MARK in src:
        print("Already patched; no changes.")
        return 0

    bak = backup(F)
    print("BACKUP:", bak)

    # Ensure import re exists
    if re.search(r"^\s*import\s+re\s*$", src, flags=re.MULTILINE) is None:
        # add near top after imports
        lines = src.splitlines(True)
        last_imp = 0
        for i, line in enumerate(lines):
            if line.startswith("import ") or line.startswith("from "):
                last_imp = i
        insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
        src = src[:insert_at] + "import re\n" + src[insert_at:]

    # 1) Update _print_evidence signature to accept note_text=None
    # def _print_evidence(evidence_items, state):
    src2, n = re.subn(
        r"def\s+_print_evidence\(\s*evidence_items\s*,\s*state\s*\)\s*:",
        "def _print_evidence(evidence_items, state, note_text=None):",
        src,
        count=1
    )
    if n == 0:
        print("ERROR: could not find def _print_evidence(evidence_items, state):")
        return 2

    src = src2

    # 2) In _print_note, pass note_text into _print_evidence call
    # _print_evidence(evidence_items, state)
    src2, n = re.subn(
        r"_print_evidence\(\s*evidence_items\s*,\s*state\s*\)",
        "_print_evidence(evidence_items, state, note_text)",
        src,
        count=1
    )
    if n == 0:
        print("ERROR: could not find _print_evidence(evidence_items, state) call to update")
        return 3

    src = src2

    # 3) Insert helper functions once (top-level)
    helpers = f"""
# {MARK}
def _cc_norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\\s+", " ", s).strip()
    return s

def _cc_split_terms(dx: str):
    dx = (dx or "").strip()
    if not dx:
        return []
    inside = re.findall(r"\\(([^)]+)\\)", dx)
    outside = re.sub(r"\\([^)]*\\)", " ", dx)
    parts = [outside] + inside
    terms = []
    for p in parts:
        for t in re.split(r"[;/,]|\\bor\\b|\\band\\b", p, flags=re.IGNORECASE):
            t = t.strip()
            if len(t) >= 4:
                terms.append(t)
    out = []
    seen = set()
    for t in terms:
        tn = _cc_norm(t)
        if tn and tn not in seen:
            seen.add(tn)
            out.append(t)
    return out

def _cc_terms_from_note_text(note_text: str):
    txt = note_text or ""
    # Most reliable: use the exact working diagnosis phrase if present
    # Look for a parenthetical dx like "lateral epicondylitis (tennis elbow)"
    m = re.search(r"([A-Za-z][A-Za-z\\s\\-]{6,80}\\([A-Za-z][A-Za-z\\s\\-]{3,80}\\))", txt)
    if m:
        return _cc_split_terms(m.group(1))
    # Fallback: search for "Diagnosis:" or "Assessment:" lines
    m2 = re.search(r"(Diagnosis|Assessment)\\s*:\\s*([^\\n\\r]{{6,140}})", txt, flags=re.IGNORECASE)
    if m2:
        return _cc_split_terms(m2.group(2))
    return []

def _cc_evidence_title_ok(title: str, state, note_text: str) -> bool:
    terms = _cc_terms_from_note_text(note_text)
    if not terms:
        # If we can't infer dx terms, do NOT filter (avoid hiding everything)
        return True
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
"""

    if MARK not in src:
        # insert after imports
        lines = src.splitlines(True)
        last_imp = 0
        for i, line in enumerate(lines):
            if line.startswith("import ") or line.startswith("from "):
                last_imp = i
        insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
        src = src[:insert_at] + "\n" + helpers + "\n" + src[insert_at:]

    # 4) Replace gating call inside _print_evidence to use note_text
    # if _cc_evidence_title_ok(title, state):
    src2, n = re.subn(
        r"if\s+_cc_evidence_title_ok\(\s*title\s*,\s*state\s*\)\s*:",
        "if _cc_evidence_title_ok(title, state, note_text):",
        src
    )
    # If it wasn't present (older patch), gate the print line directly:
    if n == 0:
        target = 'print(f"- {title}. Accessed {accessed}. {url}")'
        if target in src:
            src = src.replace(
                target,
                'if _cc_evidence_title_ok(title, state, note_text):\n            print(f"- {title}. Accessed {accessed}. {url}")',
                1
            )
        else:
            print("ERROR: could not locate an evidence print line to gate")
            return 4
    else:
        src = src2

    F.write_text(src, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
