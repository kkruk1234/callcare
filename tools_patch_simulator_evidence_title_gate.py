from __future__ import annotations

import re
import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_TITLE_GATE"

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

    needle = 'print(f"- {title}. Accessed {accessed}. {url}")'
    pos = src.find(needle)
    if pos == -1:
        print("ERROR: could not find target print line")
        return 2

    # Determine indentation of the print line
    line_start = src.rfind("\n", 0, pos) + 1
    line_end = src.find("\n", line_start)
    if line_end == -1:
        line_end = len(src)
    line = src[line_start:line_end]
    indent = ""
    for ch in line:
        if ch in (" ", "\t"):
            indent += ch
        else:
            break

    bak = backup(F)
    print("BACKUP:", bak)

    gate = f"""{indent}# {MARK}
{indent}def _cc_norm(s: str) -> str:
{indent}    s = (s or "").lower()
{indent}    s = re.sub(r"\\s+", " ", s).strip()
{indent}    return s
{indent}
{indent}def _cc_split_terms(dx: str):
{indent}    dx = (dx or "").strip()
{indent}    if not dx:
{indent}        return []
{indent}    inside = re.findall(r"\\(([^)]+)\\)", dx)
{indent}    outside = re.sub(r"\\([^)]*\\)", " ", dx)
{indent}    parts = [outside] + inside
{indent}    terms = []
{indent}    for p in parts:
{indent}        for t in re.split(r"[;/,]|\\bor\\b|\\band\\b", p, flags=re.IGNORECASE):
{indent}            t = t.strip()
{indent}            if len(t) >= 4:
{indent}                terms.append(t)
{indent}    out = []
{indent}    seen = set()
{indent}    for t in terms:
{indent}        tn = _cc_norm(t)
{indent}        if tn and tn not in seen:
{indent}            seen.add(tn)
{indent}            out.append(t)
{indent}    return out
{indent}
{indent}# Working diagnosis string (prefer NoteDraft.working_diagnosis)
{indent}_wd = ""
{indent}try:
{indent}    _wd = str(getattr(note_draft, "working_diagnosis", "") or getattr(note_draft, "diagnosis", "") or "").strip()
{indent}except Exception:
{indent}    _wd = ""
{indent}_terms = _cc_split_terms(_wd)
{indent}if _terms:
{indent}    _tn = _cc_norm(title)
{indent}    if not any(_cc_norm(t) in _tn for t in _terms):
{indent}        continue
"""

    # Ensure we have `re` imported in file. If not, add near top.
    if re.search(r"^\s*import\s+re\s*$", src, flags=re.MULTILINE) is None:
        # Insert after first import block line
        m = re.search(r"^(import .+|from .+ import .+)\n", src, flags=re.MULTILINE)
        if m:
            insert_at = m.end()
            src = src[:insert_at] + "import re\n" + src[insert_at:]
        else:
            src = "import re\n" + src

        # recompute print position since src changed
        pos = src.find(needle)
        line_start = src.rfind("\n", 0, pos) + 1

    # Insert gate immediately before the print line
    src2 = src[:line_start] + gate + src[line_start:]
    F.write_text(src2, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
