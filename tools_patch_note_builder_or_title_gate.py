from __future__ import annotations

import json
import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_OR_TITLE_GATE_FINAL"

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found")
        return 1

    src = NB.read_text(encoding="utf-8", errors="ignore")
    if MARK in src:
        print("Already patched; no changes.")
        return 0

    pos = src.find("return NoteDraft(")
    if pos == -1:
        print("ERROR: could not find 'return NoteDraft('")
        return 2

    chunk = src[pos:pos+2500]
    m = re.search(r"\bevidence\s*=\s*([A-Za-z_][A-Za-z0-9_]*)", chunk)
    if not m:
        print("ERROR: could not find evidence=... near NoteDraft")
        return 3
    ev_var = m.group(1)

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

    bak = backup(NB)
    print("BACKUP:", bak)
    print("TARGET_EVIDENCE_VAR:", ev_var)

    block = f"""
{indent}# {MARK}
{indent}try:
{indent}    import re, json
{indent}    from pathlib import Path
{indent}    from app.clinical.evidence_utils import ensure_evidence_dict
{indent}    from app.rag.auto_acquire import acquire_ingest_reindex
{indent}
{indent}    def _norm(s: str) -> str:
{indent}        s = (s or "").lower()
{indent}        s = re.sub(r"\\s+", " ", s).strip()
{indent}        return s
{indent}
{indent}    def _split_dx_terms(dx: str):
{indent}        dx = (dx or "").strip()
{indent}        if not dx:
{indent}            return []
{indent}        # Extract inside parentheses as separate term(s)
{indent}        inside = re.findall(r"\\(([^)]+)\\)", dx)
{indent}        outside = re.sub(r"\\([^)]*\\)", " ", dx)
{indent}        parts = [outside] + inside
{indent}        terms = []
{indent}        for p in parts:
{indent}            for t in re.split(r"[;/,]|\\bor\\b|\\band\\b", p, flags=re.IGNORECASE):
{indent}                t = t.strip()
{indent}                if len(t) >= 4:
{indent}                    terms.append(t)
{indent}        # Dedupe normalized
{indent}        out = []
{indent}        seen = set()
{indent}        for t in terms:
{indent}            tn = _norm(t)
{indent}            if tn and tn not in seen:
{indent}                seen.add(tn)
{indent}                out.append(t)
{indent}        return out
{indent}
{indent}    def _title_of(x) -> str:
{indent}        if isinstance(x, dict):
{indent}            return str(x.get("title") or "")
{indent}        return str(getattr(x, "title", "") or "")
{indent}
{indent}    def _title_matches_any(title: str, terms):
{indent}        tt = _norm(title)
{indent}        for term in terms:
{indent}            if _norm(term) in tt:
{indent}                return True
{indent}        return False
{indent}
{indent}    # Pull working diagnosis from in-scope note/state
{indent}    _wd = ""
{indent}    if "note" in locals():
{indent}        _wd = str(getattr(note, "working_diagnosis", "") or getattr(note, "diagnosis", "") or "").strip()
{indent}    if not _wd and "state" in locals():
{indent}        _wd = str(getattr(state, "working_diagnosis", "") or "").strip()
{indent}
{indent}    terms = _split_dx_terms(_wd)
{indent}
{indent}    _ev = {ev_var} if "{ev_var}" in locals() else []
{indent}    _ev_norm = [ensure_evidence_dict(e) for e in (_ev or [])]
{indent}
{indent}    # STRICT OR-TITLE GATE
{indent}    strict = [e for e in _ev_norm if terms and _title_matches_any(str(e.get("title") or ""), terms)]
{indent}
{indent}    # If not enough, auto-acquire ONLY title-matching results, then re-filter
{indent}    if terms and len(strict) < 3:
{indent}        q = f'"{{terms[0]}}" guideline treatment management'
{indent}        acquire_ingest_reindex(query=q, max_urls=6, force=False, required_title_terms=terms, time_budget_sec=12.0)
{indent}
{indent}        # Attach from library by URL by scanning source.json; only keep title-matching ones
{indent}        LIB = Path("data") / "sources" / "library"
{indent}        incoming = []
{indent}        if LIB.exists():
{indent}            for p in LIB.rglob("source.json"):
{indent}                try:
{indent}                    srcj = json.loads(p.read_text(encoding="utf-8"))
{indent}                    if not isinstance(srcj, dict):
{indent}                        continue
{indent}                    title = (srcj.get("title") or "").strip()
{indent}                    url = (srcj.get("url") or srcj.get("source_url") or "").strip()
{indent}                    if not title or not url:
{indent}                        continue
{indent}                    if not _title_matches_any(title, terms):
{indent}                        continue
{indent}                    incoming.append({{"title": title, "url": url, "source": "auto_acquire", "snippet": title[:240]}})
{indent}                except Exception:
{indent}                    continue
{indent}
{indent}        # Merge + dedupe, then re-apply strict cap 5
{indent}        seen = set((str(e.get("url") or ""), str(e.get("title") or "")) for e in strict)
{indent}        for e in incoming:
{indent}            e2 = ensure_evidence_dict(e)
{indent}            key = (str(e2.get("url") or ""), str(e2.get("title") or ""))
{indent}            if key in seen:
{indent}                continue
{indent}            seen.add(key)
{indent}            strict.append(e2)
{indent}
{indent}    {ev_var} = strict[:5]
{indent}except Exception:
{indent}    pass
"""

    src2 = src[:line_start] + block + src[line_start:]
    NB.write_text(src2, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
