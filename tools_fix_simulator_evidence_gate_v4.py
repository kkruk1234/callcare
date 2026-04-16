from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_GATE_V4"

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
        return True
    tn = _cc_norm(title)
    return any(_cc_norm(t) in tn for t in terms)
"""

def ensure_import_re(src: str) -> str:
    if re.search(r"^\\s*import\\s+re\\s*$", src, flags=re.MULTILINE):
        return src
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

def patch_def_print_evidence(src: str) -> tuple[str, bool]:
    """
    Match:
      def _print_evidence(<params>) -> ...:
    or
      def _print_evidence(<params>):
    """
    pat = re.compile(r"(\\ndef\\s+_print_evidence\\s*\\()([^\\)]*)(\\)\\s*(?:->\\s*[^:]+)?\\s*:)")

    m = pat.search(src)
    if not m:
        return src, False

    params = m.group(2)
    if "note_text" in params:
        return src, True

    params2 = params.strip()
    if not params2:
        new_params = "note_text=None"
    else:
        new_params = params2 + ", note_text=None"

    src2 = src[:m.start(2)] + new_params + src[m.end(2):]
    return src2, True

def patch_print_note_to_pass_note_text(src: str) -> tuple[str, bool]:
    """
    Make sure _print_note has note_text defined and passes it to _print_evidence.
    We don't assume exact variable names; we patch the call site to add note_text.
    """
    changed = False

    # Ensure note_text exists somewhere in _print_note: add right after def line.
    m = re.search(r"\\ndef\\s+_print_note\\s*\\([^\\)]*\\)\\s*(?:->\\s*[^:]+)?\\s*:", src)
    if m:
        after = src[m.end(): m.end()+1200]
        if "note_text" not in after[:600]:
            # Determine indent by first indented line
            mm = re.search(r"\\n([ \\t]+)\\S", after)
            ind = mm.group(1) if mm else "    "
            inject = (
                f"\n{ind}# {MARK} cache note text for evidence gating\n"
                f"{ind}note_text = ''\n"
                f"{ind}try:\n"
                f"{ind}    note_text = str(note or '')\n"
                f"{ind}except Exception:\n"
                f"{ind}    note_text = ''\n"
            )
            # insert after the def line newline
            nl = src.find("\n", m.end())
            if nl != -1:
                src = src[:nl+1] + inject + src[nl+1:]
                changed = True

    # Patch call site: _print_evidence(evidence_items, state) -> _print_evidence(evidence_items, state, note_text)
    # Allow spaces/newlines.
    call_pat = re.compile(r"_print_evidence\\(\\s*evidence_items\\s*,\\s*state\\s*\\)")
    if call_pat.search(src):
        src = call_pat.sub("_print_evidence(evidence_items, state, note_text)", src, count=1)
        changed = True

    return src, changed

def gate_print_line(src: str) -> tuple[str, bool]:
    target = 'print(f"- {title}. Accessed {accessed}. {url}")'
    if target not in src:
        return src, False
    lines = src.splitlines(True)
    for i, line in enumerate(lines):
        if target in line:
            ind = re.match(r"(\\s*)", line).group(1)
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

    src, ok = patch_def_print_evidence(src)
    if not ok:
        # Print helpful diagnostics without asking you to paste anything
        defs = [ln for ln in src.splitlines() if "def _print_evidence" in ln]
        print("ERROR: could not match def _print_evidence(...) line. Found candidates:")
        for d in defs[:5]:
            print(d)
        F.write_text(src, encoding="utf-8")
        return 2

    src, _ = patch_print_note_to_pass_note_text(src)

    src, ok2 = gate_print_line(src)
    if not ok2:
        print("ERROR: could not find Evidence Used print line to gate")
        F.write_text(src, encoding="utf-8")
        return 3

    F.write_text(src, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
