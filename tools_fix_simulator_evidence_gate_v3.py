from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_GATE_V3"

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

HELPERS = f"""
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
    m = re.search(r"([A-Za-z][A-Za-z\\s\\-]{{6,80}}\\([A-Za-z][A-Za-z\\s\\-]{{3,80}}\\))", txt)
    if m:
        return _cc_split_terms(m.group(1))
    m2 = re.search(r"(Diagnosis|Assessment)\\s*:\\s*([^\\n\\r]{{6,140}})", txt, flags=re.IGNORECASE)
    if m2:
        return _cc_split_terms(m2.group(2))
    return []

def _cc_evidence_title_ok(title: str, note_text: str) -> bool:
    terms = _cc_terms_from_note_text(note_text)
    if not terms:
        # If we can't infer dx terms, don't filter (avoid hiding everything)
        return True
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
"""

def ensure_import_re(src: str) -> str:
    if re.search(r"^\\s*import\\s+re\\s*$", src, flags=re.MULTILINE):
        return src
    # Insert after last import
    lines = src.splitlines(True)
    last_imp = 0
    for i, line in enumerate(lines):
        if line.startswith("import ") or line.startswith("from "):
            last_imp = i
    insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
    return src[:insert_at] + "import re\n" + src[insert_at:]

def ensure_helpers(src: str) -> str:
    if MARK in src:
        return src
    # Insert after imports
    lines = src.splitlines(True)
    last_imp = 0
    for i, line in enumerate(lines):
        if line.startswith("import ") or line.startswith("from "):
            last_imp = i
    insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
    return src[:insert_at] + "\n" + HELPERS + "\n" + src[insert_at:]

def patch_print_evidence_signature(src: str) -> tuple[str, bool]:
    """
    Find def _print_evidence(<params>): and add note_text=None if not present.
    Supports type hints and defaults.
    """
    pat = re.compile(r"(\\ndef\\s+_print_evidence\\s*\\()([^\\)]*)(\\)\\s*:)")

    m = pat.search(src)
    if not m:
        return src, False

    params = m.group(2)
    if "note_text" in params:
        return src, True

    # Add note_text=None as last param
    params2 = params.strip()
    if params2 == "":
        new_params = "note_text=None"
    else:
        new_params = params2 + ", note_text=None"

    src2 = src[:m.start(2)] + new_params + src[m.end(2):]
    return src2, True

def patch_print_note_callsite(src: str) -> tuple[str, bool]:
    """
    Update call _print_evidence(evidence_items, state) to pass note_text when available.
    We assume _print_note has local note_text variable (it prints the note).
    If not, we define note_text earlier as the note string.
    """
    changed = False

    # Ensure _print_note defines note_text as the note string (packet.note)
    # Look for def _print_note( ... ):
    m_note = re.search(r"\\ndef\\s+_print_note\\s*\\([^\\)]*\\)\\s*:", src)
    if m_note:
        # Find first line after def
        line_end = src.find("\n", m_note.end())
        if line_end != -1:
            # If note_text already defined, skip; else add a safe one that uses 'note' variable if present.
            block_region = src[m_note.end(): m_note.end()+800]
            if "note_text" not in block_region:
                indent = re.search(r"\\n([ \\t]+)\\S", block_region)
                ind = indent.group(1) if indent else "    "
                inject = f"\n{ind}# {MARK} cache note text for evidence gating\n{ind}note_text = ''\n{ind}try:\n{ind}    note_text = str(note or '')\n{ind}except Exception:\n{ind}    note_text = ''\n"
                src = src[:line_end] + inject + src[line_end:]
                changed = True

    # Replace typical call forms
    patterns = [
        r"_print_evidence\\(\\s*evidence_items\\s*,\\s*state\\s*\\)",
        r"_print_evidence\\(\\s*evidence_items\\s*,\\s*state\\s*,\\s*\\)",
    ]
    for pat in patterns:
        if re.search(pat, src):
            src = re.sub(pat, "_print_evidence(evidence_items, state, note_text)", src, count=1)
            changed = True
            break

    return src, changed

def gate_print_line(src: str) -> tuple[str, bool]:
    """
    Gate the exact print line that formats evidence.
    """
    target = 'print(f"- {title}. Accessed {accessed}. {url}")'
    if target not in src:
        return src, False

    # Determine indentation of the print line
    lines = src.splitlines(True)
    for i, line in enumerate(lines):
        if target in line:
            indent = re.match(r"(\\s*)", line).group(1)
            gated = (
                f"{indent}if _cc_evidence_title_ok(title, note_text):\n"
                f"{indent}    {target}\n"
            )
            lines[i] = gated
            return "".join(lines), True
    return src, False

def main() -> int:
    if not F.exists():
        print("ERROR: simulate_text_call.py not found")
        return 1

    src = F.read_text(encoding="utf-8", errors="ignore")
    bak = backup(F)
    print("BACKUP:", bak)

    src = ensure_import_re(src)
    src = ensure_helpers(src)

    src, ok_sig = patch_print_evidence_signature(src)
    if not ok_sig:
        print("ERROR: could not find def _print_evidence(...) in simulate_text_call.py")
        F.write_text(src, encoding="utf-8")
        return 2

    src, _ = patch_print_note_callsite(src)

    src, ok_gate = gate_print_line(src)
    if not ok_gate:
        print("ERROR: could not find the Evidence Used print line to gate")
        F.write_text(src, encoding="utf-8")
        return 3

    F.write_text(src, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
