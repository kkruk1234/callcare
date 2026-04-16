from __future__ import annotations

import re, time
from pathlib import Path

F = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_DX_TERMS_TRIGGER_AND_TITLE_GATE_V1"

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: note_builder.py not found")
        return 1

    s = F.read_text(encoding="utf-8", errors="ignore")
    if MARK in s:
        print("Already patched; no changes.")
        return 0

    bak = backup(F)
    print("BACKUP:", bak)

    # 1) Insert helper functions once (near sufficiency flags)
    insert_anchor = "def _cc_evidence_sufficiency_flags"
    idx = s.find(insert_anchor)
    if idx == -1:
        print("ERROR: could not find _cc_evidence_sufficiency_flags")
        return 2

    helper = f"""
# {MARK}
def _cc_dx_terms(dx_text: str):
    import re
    dx = (dx_text or "").strip()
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
        tn = re.sub(r"\\s+", " ", t.lower()).strip()
        if tn and tn not in seen:
            seen.add(tn)
            out.append(t)
    return out

def _cc_title_has_dx(title: str, dx_terms):
    t = (title or "").lower()
    t = re.sub(r"\\s+", " ", t).strip()
    return any(re.sub(r"\\s+", " ", (x or "").lower()).strip() in t for x in (dx_terms or []))
"""
    s = s[:idx] + helper + "\n" + s[idx:]

    # 2) Rewrite _cc_evidence_sufficiency_flags to use dx terms rather than exact dx string
    # Find function body range crudely: from def line to next "\n\ndef " after it.
    m = re.search(r"def _cc_evidence_sufficiency_flags\(.*?\):", s)
    if not m:
        print("ERROR: could not locate sufficiency def after insertion")
        return 3
    start = m.start()
    m2 = re.search(r"\n\ndef\s+", s[m.end():])
    end = (m.end() + m2.start()) if m2 else len(s)

    new_fn = """
def _cc_evidence_sufficiency_flags(evidence_list, dx_text: str):
    \"\"\"Deterministic sufficiency detector using dx TERM matching.\"\"\"
    dx_terms = _cc_dx_terms(dx_text)
    if not dx_terms:
        return (True, True, True)

    dx_hits = 0
    dosing_hits = 0
    treat_hits = 0

    for e in (evidence_list or []):
        try:
            title = str(e.get("title") or "").lower()
            url = str(e.get("url") or "").lower()
            snip = str(e.get("snippet") or "").lower()
        except Exception:
            continue

        blob = " ".join([title, url, snip[:400]])

        if any(t.lower() in blob for t in dx_terms):
            dx_hits += 1

        if any(k in blob for k in [" mg", " mcg", " g/", " qd", " bid", " tid", " q6", " q8", " q12", "max daily", "maximum daily", "daily dose"]):
            dosing_hits += 1

        if any(k in blob for k in ["treat", "therapy", "management", "guideline", "recommend", "first-line", "first line"]):
            treat_hits += 1

    need_dx_more = dx_hits < 3
    need_dosing_more = dosing_hits < 1
    need_treatment_more = treat_hits < 1
    return (need_dx_more, need_treatment_more, need_dosing_more)
"""
    s = s[:start] + new_fn + s[end:]

    # 3) Inject last-mile title gate + acquire/attach immediately before "return NoteDraft(" inside build_note()
    mb = re.search(r"^def\s+build_note\s*\(.*?\)\s*:", s, flags=re.MULTILINE)
    if not mb:
        print("ERROR: build_note not found")
        return 4
    build_start = mb.start()

    mr = re.search(r"^(\s*)return\s+NoteDraft\s*\(", s[build_start:], flags=re.MULTILINE)
    if not mr:
        print("ERROR: return NoteDraft( not found in build_note")
        return 5
    indent = mr.group(1)
    ret_pos = build_start + mr.start()

    inject = f"""
{indent}# {MARK} last-mile: derive dx terms, gate Evidence Used by TITLE, auto-acquire if <3
{indent}try:
{indent}    import inspect, json
{indent}    from pathlib import Path
{indent}    # derive dx text from state
{indent}    _cc_dx_text = ""
{indent}    for _a in ("working_diagnosis","pathway_label","pathway_id"):
{indent}        try:
{indent}            v = getattr(state, _a, "")
{indent}            if v:
{indent}                _cc_dx_text = str(v).strip()
{indent}                break
{indent}        except Exception:
{indent}            pass
{indent}    if _cc_dx_text and "_" in _cc_dx_text and " " not in _cc_dx_text and "(" not in _cc_dx_text:
{indent}        _cc_dx_text = _cc_dx_text.replace("_"," ")
{indent}    _cc_terms = _cc_dx_terms(_cc_dx_text)
{indent}
{indent}    # gate existing evidence by TITLE terms
{indent}    evidence = [ensure_evidence_dict(x) for x in (evidence or [])]
{indent}    evidence = [e for e in evidence if _cc_title_has_dx(str(e.get("title") or ""), _cc_terms)]
{indent}
{indent}    if _cc_terms and len(evidence) < 3:
{indent}        # trigger acquire (best-effort)
{indent}        try:
{indent}            from app.rag import auto_acquire as aa
{indent}            fn = getattr(aa, "acquire_ingest_reindex", None)
{indent}            if callable(fn):
{indent}                sig = inspect.signature(fn)
{indent}                kwargs = {{"query": str(_cc_terms[0]) + " guideline treatment"}}
{indent}                if "max_urls" in sig.parameters: kwargs["max_urls"] = 6
{indent}                if "force" in sig.parameters: kwargs["force"] = False
{indent}                if "allowed_domains" in sig.parameters:
{indent}                    kwargs["allowed_domains"] = ["nhs.uk","nice.org.uk","aafp.org","dailymed.nlm.nih.gov","cdc.gov","nih.gov","medlineplus.gov"]
{indent}                fn(**kwargs)
{indent}        except Exception:
{indent}            pass
{indent}
{indent}        # attach from library by TITLE terms (no FAISS dependence)
{indent}        try:
{indent}            LIB = Path("data") / "sources" / "library"
{indent}            if LIB.exists():
{indent}                for p in LIB.rglob("source.json"):
{indent}                    try:
{indent}                        sj = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
{indent}                        if not isinstance(sj, dict):
{indent}                            continue
{indent}                        t = str(sj.get("title") or "")
{indent}                        u = str(sj.get("url") or sj.get("source_url") or "")
{indent}                        if not t or not u:
{indent}                            continue
{indent}                        if _cc_title_has_dx(t, _cc_terms):
{indent}                            evidence.append(ensure_evidence_dict({{"title": t, "url": u, "snippet": t[:240], "source": "library"}}))
{indent}                    except Exception:
{indent}                        continue
{indent}        except Exception:
{indent}            pass
{indent}
{indent}    # final gate + cap
{indent}    if _cc_terms:
{indent}        evidence = [e for e in evidence if _cc_title_has_dx(str(e.get("title") or ""), _cc_terms)]
{indent}    evidence = evidence[:5]
{indent}
{indent}    # log so you can verify trigger conditions
{indent}    try:
{indent}        Path("logs").mkdir(exist_ok=True)
{indent}        with open("logs/lastmile_title_gate.jsonl","a",encoding="utf-8") as f:
{indent}            f.write(json.dumps({{"ts": time.time(), "dx": _cc_dx_text, "terms": _cc_terms, "evidence_after": len(evidence)}}) + "\\n")
{indent}    except Exception:
{indent}        pass
{indent}except Exception:
{indent}    pass

"""
    s = s[:ret_pos] + inject + s[ret_pos:]

    F.write_text(s, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
