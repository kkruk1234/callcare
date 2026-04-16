from __future__ import annotations

import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_STRICT_TITLE_EVIDENCE_ONLY"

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

    # Identify evidence variable used in NoteDraft(evidence=VAR)
    chunk = src[pos:pos+2500]
    m = re.search(r"\bevidence\s*=\s*([A-Za-z_][A-Za-z0-9_]*)", chunk)
    if not m:
        print("ERROR: could not find evidence=... argument near NoteDraft")
        return 3
    ev_var = m.group(1)

    # Indentation of the return line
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
{indent}    import re, os, json
{indent}    from pathlib import Path
{indent}    from app.clinical.evidence_utils import ensure_evidence_dict
{indent}    from app.rag.auto_acquire import acquire_ingest_reindex
{indent}
{indent}    # Resolve working diagnosis text (strict phrase match in titles)
{indent}    _dx = ""
{indent}    if "note" in locals():
{indent}        _dx = str(getattr(note, "diagnosis", "") or getattr(note, "working_diagnosis", "") or "").strip()
{indent}    if not _dx and "state" in locals():
{indent}        _dx = str(getattr(state, "working_diagnosis", "") or "").strip()
{indent}    if not _dx:
{indent}        for _n in ["working_diagnosis", "diagnosis", "dx", "final_dx"]:
{indent}            if _n in locals() and str(locals().get(_n) or "").strip():
{indent}                _dx = str(locals().get(_n) or "").strip()
{indent}                break
{indent}
{indent}    def _norm(s: str) -> str:
{indent}        s = (s or "").lower()
{indent}        s = re.sub(r"\\s+", " ", s).strip()
{indent}        return s
{indent}
{indent}    _dx_norm = _norm(_dx)
{indent}
{indent}    def _title_of(x):
{indent}        if isinstance(x, dict):
{indent}            return str(x.get("title") or "")
{indent}        return str(getattr(x, "title", "") or "")
{indent}
{indent}    def _url_of(x):
{indent}        if isinstance(x, dict):
{indent}            return str(x.get("url") or "")
{indent}        return str(getattr(x, "url", "") or "")
{indent}
{indent}    def _title_has_dx(title: str) -> bool:
{indent}        if not _dx_norm:
{indent}            return False
{indent}        return _dx_norm in _norm(title)
{indent}
{indent}    # Normalize current evidence list
{indent}    _ev = {ev_var} if "{ev_var}" in locals() else []
{indent}    _ev_norm = [ensure_evidence_dict(e) for e in (_ev or [])]
{indent}
{indent}    # STRICT FILTER: keep only titles containing working diagnosis phrase
{indent}    _strict = [e for e in _ev_norm if _title_has_dx(str(e.get("title") or ""))]
{indent}
{indent}    # If not enough, auto-acquire MORE, but still keep only strict-title matches
{indent}    if _dx_norm and len(_strict) < 3:
{indent}        # Query explicitly includes the dx phrase; this increases chance of title matches
{indent}        q = f'"{{_dx}}" guideline treatment management'
{indent}        r = acquire_ingest_reindex(query=q, max_urls=8, force=False)
{indent}
{indent}        urls = []
{indent}        if isinstance(r, dict):
{indent}            urls = r.get("urls") or r.get("allowed_urls") or r.get("allowed") or r.get("urls_allowed") or []
{indent}        else:
{indent}            urls = getattr(r, "urls", None) or getattr(r, "allowed_urls", None) or []
{indent}        urls = [u for u in urls if isinstance(u, str) and u.strip()]
{indent}
{indent}        # Attach from library by URL, but only if title contains dx
{indent}        LIB = Path("data") / "sources" / "library"
{indent}        want = set(urls)
{indent}        incoming = []
{indent}        if LIB.exists() and want:
{indent}            for p in LIB.rglob("source.json"):
{indent}                try:
{indent}                    srcj = json.loads(p.read_text(encoding="utf-8"))
{indent}                    if not isinstance(srcj, dict):
{indent}                        continue
{indent}                    u = (srcj.get("url") or srcj.get("source_url") or "").strip()
{indent}                    if not u or u not in want:
{indent}                        continue
{indent}                    title = (srcj.get("title") or "").strip() or u
{indent}                    if not _title_has_dx(title):
{indent}                        continue
{indent}                    content_path = p.parent / "content.txt"
{indent}                    text = ""
{indent}                    if content_path.exists():
{indent}                        text = content_path.read_text(encoding="utf-8", errors="ignore").strip()
{indent}                    incoming.append({{"title": title, "url": u, "source": "auto_acquire", "snippet": (text[:360] if text else title)[:360]}})
{indent}                except Exception:
{indent}                    continue
{indent}
{indent}        # Merge + dedupe, then re-apply strict filter
{indent}        seen = set((str(e.get("url") or ""), str(e.get("title") or "")) for e in _strict)
{indent}        for e in incoming:
{indent}            e2 = ensure_evidence_dict(e)
{indent}            key = (str(e2.get("url") or ""), str(e2.get("title") or ""))
{indent}            if key in seen:
{indent}                continue
{indent}            seen.add(key)
{indent}            _strict.append(e2)
{indent}
{indent}    # Final: cap to 5 (your target 3–5)
{indent}    {ev_var} = _strict[:5]
{indent}
{indent}except Exception:
{indent}    pass
"""

    src2 = src[:line_start] + block + src[line_start:]
    NB.write_text(src2, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
