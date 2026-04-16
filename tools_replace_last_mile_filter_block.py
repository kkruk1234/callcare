from __future__ import annotations

import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")
MARKER = "CALLCARE_LAST_MILE_BEFORE_RETURN_NOTEDRAFT"

NEW_BLOCK = r"""
# CALLCARE_LAST_MILE_BEFORE_RETURN_NOTEDRAFT
try:
    import re
    from app.clinical.evidence_utils import ensure_evidence_dict

    # Identify evidence list variable in this scope
    if 'evidence_list' in locals():
        _ev = evidence_list
        _ev_name = 'evidence_list'
    elif 'evidence' in locals():
        _ev = evidence
        _ev_name = 'evidence'
    elif 'evidence_refs' in locals():
        _ev = evidence_refs
        _ev_name = 'evidence_refs'
    else:
        _ev = []
        _ev_name = None

    # Determine dx string (may be lateral epicondylitis while evidence uses tennis elbow)
    _dx = ''
    if 'note' in locals():
        _dx = str(getattr(note, 'diagnosis', '') or getattr(note, 'working_diagnosis', '') or getattr(note, 'pathway_id', '') or '').strip().lower()
    if not _dx and 'state' in locals():
        _dx = str(getattr(state, 'working_diagnosis', '') or getattr(state, 'pathway_id', '') or '').strip().lower()
    if not _dx:
        for _n in ['diagnosis','working_diagnosis','dx','final_dx','pathway_id']:
            if _n in locals() and str(locals().get(_n) or '').strip():
                _dx = str(locals().get(_n) or '').strip().lower()
                break

    _ev_norm = [ensure_evidence_dict(e) for e in (_ev or [])]

    def _tokens(text: str):
        return [t for t in re.split(r'[^a-z0-9]+', (text or '').lower()) if len(t) >= 4]

    # Seed dx terms from dx tokens
    dx_terms = set(_tokens(_dx))
    if _dx:
        dx_terms.add(_dx)

    # ALSO seed dx terms from the titles of the top evidence entries (captures synonyms like "tennis elbow")
    for e in _ev_norm[:5]:
        title = str(e.get('title') or '').lower()
        for t in _tokens(title):
            dx_terms.add(t)
        if title:
            dx_terms.add(title)

    def _matches_dx(e):
        t = str(e.get('title') or '').lower()
        u = str(e.get('url') or '').lower()
        s = str(e.get('snippet') or '').lower()
        blob = ' '.join([t, u, s[:900]])
        return any(term in blob for term in dx_terms if term)

    # Hard competing-diagnosis exclusion: if title contains a diagnosis word that isn't in dx_terms, drop it.
    # This is general: it removes pages whose main diagnosis term doesn't overlap dx terms.
    def _competing_dx_title(title: str):
        # Common diagnosis-like tokens that often represent the main topic of a page:
        # if the page title contains one of these but it doesn't overlap dx_terms, it's likely off-topic.
        toks = set(_tokens(title))
        if not toks:
            return False
        # If NONE of the title tokens overlap dx_terms, treat as off-topic
        return toks.isdisjoint(set([t for t in dx_terms if len(t) >= 4]))

    kept = []
    for e in _ev_norm:
        title = str(e.get('title') or '').lower()
        if _matches_dx(e):
            kept.append(e)
            continue
        # If the page looks like it's about another diagnosis, drop it
        if _competing_dx_title(title):
            continue
        # Otherwise keep as weakly related (e.g. drug monograph, general pain) only if not too many
        kept.append(e)

    # Prefer dx-matching items first
    dx_first = [e for e in kept if _matches_dx(e)]
    rest = [e for e in kept if not _matches_dx(e)]
    final = (dx_first + rest)[:10]

    if _ev_name == 'evidence_list':
        evidence_list = final
    elif _ev_name == 'evidence':
        evidence = final
    elif _ev_name == 'evidence_refs':
        evidence_refs = final

except Exception:
    pass
"""

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_REPLACE_LASTMILE_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found")
        return 1

    src = NB.read_text(encoding="utf-8", errors="ignore")

    # Find start of marker block
    start = src.find(f"# {MARKER}")
    if start == -1:
        print("ERROR: marker block not found")
        return 2

    # Find the end of the block: we assume it ends at the next blank line followed by a non-indented 'return NoteDraft(' line,
    # but to be safe, we remove until just before the line containing 'return NoteDraft('.
    ret = src.find("return NoteDraft(", start)
    if ret == -1:
        print("ERROR: could not find 'return NoteDraft(' after marker")
        return 3

    # Remove everything from marker start up to just before 'return NoteDraft(' line
    line_start = src.rfind("\n", 0, ret) + 1
    indent_line = src[line_start: src.find("\n", line_start) if src.find("\n", line_start) != -1 else len(src)]
    indent = ""
    for ch in indent_line:
        if ch in (" ", "\t"):
            indent += ch
        else:
            break

    bak = backup(NB)
    print("BACKUP:", bak)

    block = "\n".join([(indent + l if l.strip() else l) for l in NEW_BLOCK.splitlines()]) + "\n"
    src2 = src[:start] + block + src[line_start:]
    NB.write_text(src2, encoding="utf-8")
    print("REPLACED BLOCK IN:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
