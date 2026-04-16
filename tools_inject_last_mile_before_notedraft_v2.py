from __future__ import annotations

import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")
MARKER = "CALLCARE_LAST_MILE_V2_BEFORE_NOTEDRAFT"

RAW_BLOCK = r"""
# CALLCARE_LAST_MILE_V2_BEFORE_NOTEDRAFT
try:
    from app.clinical.evidence_utils import ensure_evidence_dict
    from app.rag.library_attach import evidence_dicts_from_urls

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

    # Identify dx text in this scope (prefer note.* if present)
    _dx = ''
    if 'note' in locals():
        _dx = str(getattr(note, 'diagnosis', '') or getattr(note, 'working_diagnosis', '') or getattr(note, 'pathway_id', '') or '').strip().lower()
    if not _dx:
        for _n in ['diagnosis','working_diagnosis','dx','final_dx','pathway_id']:
            if _n in locals() and str(locals().get(_n) or '').strip():
                _dx = str(locals().get(_n) or '').strip().lower()
                break

    # Normalize evidence to dicts
    _ev_norm = [ensure_evidence_dict(e) for e in (_ev or [])]

    def _dx_terms(dx: str):
        if not dx:
            return []
        toks = [t for t in re.split(r'[^a-z0-9]+', dx) if len(t) >= 4]
        return list(dict.fromkeys([dx] + toks))

    def _relevant(e, terms):
        t = str(e.get('title') or '').lower()
        u = str(e.get('url') or '').lower()
        s = str(e.get('snippet') or '').lower()
        blob = ' '.join([t, u, s[:900]])
        return any(term in blob for term in terms)

    _terms = _dx_terms(_dx)

    # HARD FILTER off-topic junk before NoteDraft (this is where Evidence Used should come from)
    if _terms:
        _filtered = [e for e in _ev_norm if _relevant(e, _terms)]
        if len(_filtered) >= 2:
            _ev_norm = _filtered

    # If still insufficient, try acquire->ingest, then attach from library by URL
    if _dx and _terms:
        dx_hits = 0
        for e in _ev_norm:
            blob = (' '.join([str(e.get('title') or ''), str(e.get('url') or ''), str(e.get('snippet') or '')[:400]])).lower()
            if _dx in blob:
                dx_hits += 1

        if dx_hits < 3:
            try:
                from app.rag.auto_acquire import acquire_ingest_reindex
                _q = f"{_dx} treatment guideline dosing ibuprofen naproxen acetaminophen maximum daily dose"
                _r = acquire_ingest_reindex(query=_q, max_urls=4, force=False)

                _urls = []
                if isinstance(_r, dict):
                    _urls = _r.get('urls') or _r.get('allowed_urls') or _r.get('allowed') or _r.get('urls_allowed') or []
                else:
                    _urls = getattr(_r, 'urls', None) or getattr(_r, 'allowed_urls', None) or []

                _urls = [u for u in _urls if isinstance(u, str) and u.strip()]
                _incoming = evidence_dicts_from_urls(_urls)

                if _incoming:
                    seen = set((str(e.get('url') or ''), str(e.get('title') or '')) for e in _ev_norm)
                    for e in _incoming:
                        e2 = ensure_evidence_dict(e)
                        key = (str(e2.get('url') or ''), str(e2.get('title') or ''))
                        if key in seen:
                            continue
                        seen.add(key)
                        _ev_norm.append(e2)

                    # Re-filter after merge
                    _refilt = [e for e in _ev_norm if _relevant(e, _terms)]
                    if len(_refilt) >= 2:
                        _ev_norm = _refilt
            except Exception:
                pass

    _ev_norm = _ev_norm[:10]

    # Assign back explicitly (no locals() hacks)
    if _ev_name == 'evidence_list':
        evidence_list = _ev_norm
    elif _ev_name == 'evidence':
        evidence = _ev_norm
    elif _ev_name == 'evidence_refs':
        evidence_refs = _ev_norm

except Exception:
    pass
"""

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_LASTMILE_V2_{ts}")
    bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return bak

def indent_block(block: str, indent: str) -> str:
    lines = block.splitlines()
    out = []
    for line in lines:
        if line.strip() == "":
            out.append(line)
        else:
            out.append(indent + line)
    return "\n".join(out) + "\n"

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found")
        return 1

    src = NB.read_text(encoding="utf-8")
    if MARKER in src:
        print("Already injected; no changes.")
        return 0

    m = re.search(r"^([ \t]*)NoteDraft\s*\(", src, flags=re.MULTILINE)
    if not m:
        print("ERROR: could not find NoteDraft( anchor")
        return 2

    indent = m.group(1)
    insert_at = m.start()

    bak = backup(NB)
    print("BACKUP:", bak)

    block = RAW_BLOCK.replace(MARKER, MARKER)
    block = indent_block(block, indent)

    src2 = src[:insert_at] + block + src[insert_at:]
    NB.write_text(src2, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
