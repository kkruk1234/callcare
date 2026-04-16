from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_GATE_V5"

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
    out, seen = [], set()
    for t in terms:
        tn = _cc_norm(t)
        if tn and tn not in seen:
            seen.add(tn)
            out.append(t)
    return out

def _cc_terms_from_note_text(note_text: str):
    txt = note_text or ""
    m = re.search(r"([A-Za-z][A-Za-z\\s\\-]{6,80}\\([A-Za-z][A-Za-z\\s\\-]{3,80}\\))", txt)
    if m:
        return _cc_split_terms(m.group(1))
    m2 = re.search(r"(Diagnosis|Assessment)\\s*:\\s*([^\\n\\r]{6,140})", txt, flags=re.IGNORECASE)
    if m2:
        return _cc_split_terms(m2.group(2))
    return []

def _cc_evidence_title_ok(title: str, note_text: str) -> bool:
    terms = _cc_terms_from_note_text(note_text)
    if not terms:
        return True
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
"""

def ensure_import_re(src: str) -> str:
    if re.search(r"^\\s*import\\s+re\\s*$", src, flags=re.MULTILINE):
        return src
    # Insert after last import
    lines = src.splitlines(True)
    last_imp = -1
    for i, line in enumerate(lines):
        if line.startswith("import ") or line.startswith("from "):
            last_imp = i
    insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
    return src[:insert_at] + "import re\n" + src[insert_at:]

def ensure_helpers(src: str) -> str:
    if MARK in src:
        return src
    lines = src.splitlines(True)
    last_imp = -1
    for i, line in enumerate(lines):
        if line.startswith("import ") or line.startswith("from "):
            last_imp = i
    insert_at = sum(len(lines[i]) for i in range(last_imp + 1))
    return src[:insert_at] + "\n" + HELPERS + "\n" + src[insert_at:]

def patch_def(src: str) -> tuple[str, bool]:
    # Match EXACT signature you reported, regardless of whitespace:
    # def _print_evidence(evidence_items, state=None):
    pat = re.compile(r"^(\s*)def\s+_print_evidence\s*\(\s*evidence_items\s*,\s*state\s*=\s*None\s*\)\s*:\s*$", re.MULTILINE)
    m = pat.search(src)
    if not m:
        return src, False
    indent = m.group(1)
    repl = f"{indent}def _print_evidence(evidence_items, state=None, note_text=None):"
    src2 = src[:m.start()] + repl + src[m.end():]
    return src2, True

def ensure_note_text_in_print_note(src: str) -> str:
    # In _print_note, ensure a local variable note_text exists (from 'note')
    m = re.search(r"^(\s*)def\s+_print_note\s*\([^)]*\)\s*:\s*$", src, flags=re.MULTILINE)
    if not m:
        return src
    # Insert after def line (first newline after match)
    after = src[m.end(): m.end()+800]
    if "note_text" in after[:400]:
        return src
    nl = src.find("\n", m.end())
    if nl == -1:
        return src
    ind = m.group(1) + "    "
    inject = (
        f"\n{ind}# {MARK} cache note text for evidence gating\n"
        f"{ind}note_text = ''\n"
        f"{ind}try:\n"
        f"{ind}    note_text = str(note or '')\n"
        f"{ind}except Exception:\n"
        f"{ind}    note_text = ''\n"
    )
    return src[:nl+1] + inject + src[nl+1:]

def patch_callsite(src: str) -> tuple[str, bool]:
    # Patch first occurrence of _print_evidence(evidence_items, state) to pass note_text
    pat = re.compile(r"_print_evidence\(\s*evidence_items\s*,\s*state\s*\)")
    if not pat.search(src):
        return src, False
    src2 = pat.sub("_print_evidence(evidence_items, state, note_text)", src, count=1)
    return src2, True

def gate_print_line(src: str) -> tuple[str, bool]:
    target = 'print(f"- {title}. Accessed {accessed}. {url}")'
    if target not in src:
        return src, False
    lines = src.splitlines(True)
    for i, line in enumerate(lines):
        if target in line:
            ind = re.match(r"(\s*)", line).group(1)
            lines[i] = (
                f"{ind}if _cc_evidence_title_ok(title, note_text):\n"
                f"{ind}    {target}\n"
            )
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

    src, ok = patch_def(src)
    if not ok:
        print("ERROR: could not find exact def _print_evidence(evidence_items, state=None): line")
        return 2

    src = ensure_note_text_in_print_note(src)

    src, _ = patch_callsite(src)

    src, ok2 = gate_print_line(src)
    if not ok2:
        print("ERROR: could not find Evidence Used print line to gate")
        return 3

    F.write_text(src, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
