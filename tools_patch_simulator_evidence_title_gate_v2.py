from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_TITLE_GATE_V2"

HELPERS = r'''
# CALLCARE_SIM_EVID_TITLE_GATE_V2
def _cc_norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s

def _cc_split_terms(dx: str):
    dx = (dx or "").strip()
    if not dx:
        return []
    inside = re.findall(r"\(([^)]+)\)", dx)
    outside = re.sub(r"\([^)]*\)", " ", dx)
    parts = [outside] + inside
    terms = []
    for p in parts:
        for t in re.split(r"[;/,]|\bor\b|\band\b", p, flags=re.IGNORECASE):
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

def _cc_get_note_text(note_draft):
    # Try common fields that might store the full note
    if note_draft is None:
        return ""
    if isinstance(note_draft, dict):
        for k in ["note_text", "note", "text", "narrative", "soap_note"]:
            v = note_draft.get(k)
            if isinstance(v, str) and v.strip():
                return v
        return ""
    for attr in ["note_text", "note", "text", "narrative", "soap_note"]:
        v = getattr(note_draft, attr, None)
        if isinstance(v, str) and v.strip():
            return v
    return ""

def _cc_terms_from_working_dx(note_draft):
    # 1) direct working_diagnosis/diagnosis
    wd = ""
    if note_draft is not None:
        if isinstance(note_draft, dict):
            wd = str(note_draft.get("working_diagnosis") or note_draft.get("diagnosis") or "").strip()
        else:
            wd = str(getattr(note_draft, "working_diagnosis", "") or getattr(note_draft, "diagnosis", "") or "").strip()
    if wd:
        return _cc_split_terms(wd)

    # 2) parse from note text as fallback
    txt = _cc_get_note_text(note_draft)
    if not txt:
        return []

    # Look for a phrase like "lateral epicondylitis (tennis elbow)" anywhere
    m = re.search(r"([A-Za-z][A-Za-z\s\-]{6,80}\([A-Za-z][A-Za-z\s\-]{3,80}\))", txt)
    if m:
        return _cc_split_terms(m.group(1))

    # Or "Assessment: <dx>"
    m2 = re.search(r"Assessment\s*:\s*([^\n\r]{6,120})", txt, flags=re.IGNORECASE)
    if m2:
        return _cc_split_terms(m2.group(1))

    return []

def _cc_evidence_title_ok(title: str, note_draft) -> bool:
    terms = _cc_terms_from_working_dx(note_draft)
    if not terms:
        # conservative: if we can't determine dx terms, do NOT filter (avoid hiding everything)
        return True
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
'''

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

    # Ensure `re` is imported
    if re.search(r"^\s*import\s+re\s*$", src, flags=re.MULTILINE) is None:
        # Put import re near the top, after other imports
        m = re.search(r"(\n)(\n)", src)  # first blank line
        if m:
            insert_at = m.start(2)
            src = src[:insert_at] + "import re\n" + src[insert_at:]
        else:
            src = "import re\n" + src

    # Insert helpers once near top (after imports)
    if MARK not in src:
        # Place after the last top-level import line
        lines = src.splitlines(True)
        last_imp = 0
        for i, line in enumerate(lines):
            if line.startswith("import ") or line.startswith("from "):
                last_imp = i
        insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
        src = src[:insert_at] + "\n" + HELPERS + "\n" + src[insert_at:]

    # Replace the exact Evidence Used print line with gated print
    target = 'print(f"- {title}. Accessed {accessed}. {url}")'
    if target not in src:
        print("ERROR: target Evidence Used print line not found (file format differs).")
        F.write_text(src, encoding="utf-8")
        return 2

    replacement = 'if _cc_evidence_title_ok(title, note_draft):\n            print(f"- {title}. Accessed {accessed}. {url}")'
    src = src.replace(target, replacement, 1)

    F.write_text(src, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
