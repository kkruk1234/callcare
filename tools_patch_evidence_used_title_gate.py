from __future__ import annotations

import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")
PATCH_MARK = "CALLCARE_EVIDENCE_USED_TITLE_GATE_RENDERER"

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_{PATCH_MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found")
        return 1

    src = NB.read_text(encoding="utf-8", errors="ignore")
    if PATCH_MARK in src:
        print("Already patched; no changes.")
        return 0

    # Find where Evidence Used header is added
    # We match either exact header string or the lines.append that creates it.
    header_pos = src.find('--- EVIDENCE USED ---')
    if header_pos == -1:
        header_pos = src.find('EVIDENCE USED')
    if header_pos == -1:
        print("ERROR: Could not find Evidence Used header in note_builder.py")
        return 2

    # Find the next "for ... in ..." loop after the header that likely iterates evidence
    # Search a window after the header for the first for-loop line.
    window = src[header_pos: header_pos + 2500]
    m_for = re.search(r"\n([ \t]*)for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\n", window)
    if not m_for:
        print("ERROR: Could not locate a for-loop after Evidence Used header (unexpected format).")
        return 3

    indent = m_for.group(1)
    item_var = m_for.group(2)
    list_var = m_for.group(3)

    # Compute absolute insertion point just after the for-line
    for_line_start = header_pos + m_for.start()
    for_line_end = header_pos + m_for.end()

    bak = backup(NB)
    print("BACKUP:", bak)
    print("GATING_LOOP:", f"for {item_var} in {list_var}:")

    inject = f"""{indent}    # {PATCH_MARK}
{indent}    try:
{indent}        import re
{indent}        def _cc_norm(s: str) -> str:
{indent}            s = (s or "").lower()
{indent}            s = re.sub(r"\\s+", " ", s).strip()
{indent}            return s
{indent}
{indent}        def _cc_split_terms(dx: str):
{indent}            dx = (dx or "").strip()
{indent}            if not dx:
{indent}                return []
{indent}            inside = re.findall(r"\\(([^)]+)\\)", dx)
{indent}            outside = re.sub(r"\\([^)]*\\)", " ", dx)
{indent}            parts = [outside] + inside
{indent}            terms = []
{indent}            for p in parts:
{indent}                for t in re.split(r"[;/,]|\\bor\\b|\\band\\b", p, flags=re.IGNORECASE):
{indent}                    t = t.strip()
{indent}                    if len(t) >= 4:
{indent}                        terms.append(t)
{indent}            # dedupe normalized
{indent}            out = []
{indent}            seen = set()
{indent}            for t in terms:
{indent}                tn = _cc_norm(t)
{indent}                if tn and tn not in seen:
{indent}                    seen.add(tn)
{indent}                    out.append(t)
{indent}            return out
{indent}
{indent}        # pull working dx from note/state if available
{indent}        _wd = ""
{indent}        if "note" in locals():
{indent}            _wd = str(getattr(note, "working_diagnosis", "") or getattr(note, "diagnosis", "") or "").strip()
{indent}        if not _wd and "state" in locals():
{indent}            _wd = str(getattr(state, "working_diagnosis", "") or "").strip()
{indent}        _terms = _cc_split_terms(_wd)
{indent}
{indent}        # Get title from EvidenceRef or dict
{indent}        _title = ""
{indent}        if isinstance({item_var}, dict):
{indent}            _title = str({item_var}.get("title") or "")
{indent}        else:
{indent}            _title = str(getattr({item_var}, "title", "") or "")
{indent}
{indent}        # STRICT OR: must contain any term in title
{indent}        if _terms:
{indent}            _tn = _cc_norm(_title)
{indent}            if not any(_cc_norm(t) in _tn for t in _terms):
{indent}                continue
{indent}    except Exception:
{indent}        # If gating fails, be conservative: skip the item
{indent}        continue
"""

    # Insert immediately after the "for X in Y:" line
    src2 = src[:for_line_end] + inject + src[for_line_end:]
    NB.write_text(src2, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
