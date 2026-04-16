from __future__ import annotations

import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_LASTMILE_AUTORETRIEVE_ATTACH_V1"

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

    # Find build_note and the return NoteDraft inside it
    build_pos = src.find("def build_note")
    if build_pos == -1:
        print("ERROR: could not find 'def build_note'")
        return 2

    note_pos = src.find("return NoteDraft(", build_pos)
    if note_pos == -1:
        print("ERROR: could not find 'return NoteDraft(' after build_note")
        return 3

    # Determine indentation of the return NoteDraft line
    line_start = src.rfind("\n", 0, note_pos) + 1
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

    block = f"""
{indent}# {MARK}
{indent}try:
{indent}    import re, json, inspect, time
{indent}    from pathlib import Path
{indent}
{indent}    def _cc_norm(s: str) -> str:
{indent}        s = (s or "").lower()
{indent}        s = re.sub(r"\\s+", " ", s).strip()
{indent}        return s
{indent}
{indent}    def _cc_split_dx_terms(dx: str):
{indent}        dx = (dx or "").strip()
{indent}        if not dx:
{indent}            return []
{indent}        inside = re.findall(r"\\(([^)]+)\\)", dx)
{indent}        outside = re.sub(r"\\([^)]*\\)", " ", dx)
{indent}        parts = [outside] + inside
{indent}        terms = []
{indent}        for p in parts:
{indent}            for t in re.split(r"[;/,]|\\bor\\b|\\band\\b", p, flags=re.IGNORECASE):
{indent}                t = t.strip()
{indent}                if len(t) >= 4:
{indent}                    terms.append(t)
{indent}        out, seen = [], set()
{indent}        for t in terms:
{indent}            tn = _cc_norm(t)
{indent}            if tn and tn not in seen:
{indent}                seen.add(tn)
{indent}                out.append(t)
{indent}        return out
{indent}
{indent}    def _cc_title(e):
{indent}        if isinstance(e, dict):
{indent}            return str(e.get("title") or "")
{indent}        return str(getattr(e, "title", "") or "")
{indent}
{indent}    def _cc_url(e):
{indent}        if isinstance(e, dict):
{indent}            return str(e.get("url") or "")
{indent}        return str(getattr(e, "url", "") or "")
{indent}
{indent}    def _cc_snip(e):
{indent}        if isinstance(e, dict):
{indent}            return str(e.get("snippet") or "")
{indent}        return str(getattr(e, "snippet", "") or "")
{indent}
{indent}    def _cc_as_dict(e):
{indent}        # Ensure we always have dicts with required fields including snippet
{indent}        if isinstance(e, dict):
{indent}            d = dict(e)
{indent}        else:
{indent}            d = {{
{indent}                "title": getattr(e, "title", "") or "",
{indent}                "url": getattr(e, "url", "") or "",
{indent}                "snippet": getattr(e, "snippet", "") or "",
{indent}                "source": getattr(e, "source", "") or "",
{indent}                "score": getattr(e, "score", None),
{indent}            }}
{indent}        if not d.get("snippet"):
{indent}            # snippet required by NoteDraft/EvidenceRef schema in your crashes
{indent}            d["snippet"] = (d.get("title") or d.get("url") or "")[:240]
{indent}        return d
{indent}
{indent}    def _cc_title_match_any(title: str, terms):
{indent}        tn = _cc_norm(title)
{indent}        return any(_cc_norm(t) in tn for t in terms)
{indent}
{indent}    # 1) Determine working dx string
{indent}    _wd = ""
{indent}    try:
{indent}        _wd = str(getattr(note, "working_diagnosis", "") or getattr(note, "diagnosis", "") or "").strip()
{indent}    except Exception:
{indent}        _wd = ""
{indent}    if not _wd:
{indent}        try:
{indent}            _wd = str(getattr(state, "working_diagnosis", "") or "").strip()
{indent}        except Exception:
{indent}            _wd = ""
{indent}
{indent}    _terms = _cc_split_dx_terms(_wd)
{indent}
{indent}    # 2) Identify the evidence list variable used later in NoteDraft(...)
{indent}    # Heuristic: choose the first local list-like that already contains dict/EvidenceRef items with title/url
{indent}    _cand_lists = []
{indent}    for _k, _v in list(locals().items()):
{indent}        if _k.startswith("_"):
{indent}            continue
{indent}        if isinstance(_v, list) and _v:
{indent}            # Look for evidence-ish entries
{indent}            e0 = _v[0]
{indent}            if isinstance(e0, dict) and ("title" in e0 or "url" in e0):
{indent}                _cand_lists.append(_k)
{indent}            else:
{indent}                if hasattr(e0, "title") or hasattr(e0, "url"):
{indent}                    _cand_lists.append(_k)
{indent}
{indent}    _ev_name = _cand_lists[0] if _cand_lists else None
{indent}    _ev = locals().get(_ev_name) if _ev_name else None
{indent}
{indent}    if isinstance(_ev, list) and _terms:
{indent}        # Normalize existing evidence + strict filter
{indent}        _evd = [_cc_as_dict(x) for x in _ev]
{indent}        _strict = [e for e in _evd if _cc_title_match_any(e.get("title",""), _terms)]
{indent}
{indent}        # 3) If insufficient, auto-acquire and ATTACH for this patient (no FAISS dependency)
{indent}        if len(_strict) < 3:
{indent}            _q = f"{_terms[0]} guideline treatment management"
{indent}            try:
{indent}                from app.rag import auto_acquire as _aa
{indent}                fn = getattr(_aa, "acquire_ingest_reindex", None)
{indent}                if callable(fn):
{indent}                    sig = inspect.signature(fn)
{indent}                    kwargs = {{"query": _q}}
{indent}                    if "max_urls" in sig.parameters:
{indent}                        kwargs["max_urls"] = 6
{indent}                    if "force" in sig.parameters:
{indent}                        kwargs["force"] = False
{indent}                    if "required_title_terms" in sig.parameters:
{indent}                        kwargs["required_title_terms"] = list(_terms)
{indent}                    if "time_budget_sec" in sig.parameters:
{indent}                        kwargs["time_budget_sec"] = 12.0
{indent}                    if "allowed_domains" in sig.parameters:
{indent}                        kwargs["allowed_domains"] = ["nhs.uk","nice.org.uk","aafp.org","dailymed.nlm.nih.gov","medlineplus.gov","cdc.gov","nih.gov"]
{indent}                    _res = fn(**kwargs)
{indent}                else:
{indent}                    _res = None
{indent}            except Exception as e:
{indent}                _res = {{"ok": False, "reason": f"auto_acquire_error: {{e}}" }}
{indent}
{indent}            # Attach newly acquired URLs by scanning the most recent pack if provided, otherwise scan library titles.
{indent}            _new = []
{indent}            try:
{indent}                pack = None
{indent}                if isinstance(_res, dict):
{indent}                    pack = _res.get("pack")
{indent}                if pack and Path(pack).exists():
{indent}                    pj = json.loads(Path(pack).read_text(encoding="utf-8", errors="ignore"))
{indent}                    urls = pj.get("urls") or []
{indent}                    titles_by_url = pj.get("titles_by_url") or {{}}
{indent}                    for u in urls:
{indent}                        t = str(titles_by_url.get(u) or "")
{indent}                        if t and _cc_title_match_any(t, _terms):
{indent}                            _new.append({{"title": t, "url": u, "snippet": t[:240], "source": "auto_acquire"}})
{indent}            except Exception:
{indent}                pass
{indent}
{indent}            if not _new:
{indent}                # Fallback: scan library for title-matching sources and attach by title/url
{indent}                try:
{indent}                    LIB = Path("data") / "sources" / "library"
{indent}                    if LIB.exists():
{indent}                        for p in LIB.rglob("source.json"):
{indent}                            try:
{indent}                                sj = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
{indent}                                if not isinstance(sj, dict):
{indent}                                    continue
{indent}                                t = str(sj.get("title") or "")
{indent}                                u = str(sj.get("url") or sj.get("source_url") or "")
{indent}                                if not t or not u:
{indent}                                    continue
{indent}                                if _cc_title_match_any(t, _terms):
{indent}                                    _new.append({{"title": t, "url": u, "snippet": t[:240], "source": "library"}})
{indent}                            except Exception:
{indent}                                continue
{indent}                except Exception:
{indent}                    pass
{indent}
{indent}            # Merge/dedupe and re-apply strict title filter
{indent}            seen = set((e.get("title",""), e.get("url","")) for e in _strict)
{indent}            for e in _new:
{indent}                e2 = _cc_as_dict(e)
{indent}                key = (e2.get("title",""), e2.get("url",""))
{indent}                if key in seen:
{indent}                    continue
{indent}                if _cc_title_match_any(e2.get("title",""), _terms):
{indent}                    seen.add(key)
{indent}                    _strict.append(e2)
{indent}
{indent}        # Cap and write back to the evidence list used by NoteDraft
{indent}        locals()[_ev_name] = _strict[:5]
{indent}except Exception:
{indent}    pass
"""

    NB.write_text(src[:line_start] + block + src[line_start:], encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
