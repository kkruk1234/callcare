from __future__ import annotations

import time
from pathlib import Path

F = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_DX_TITLE_GATE_V2"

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

    bpos = s.find("def build_note")
    if bpos == -1:
        print("ERROR: could not find 'def build_note' substring")
        return 2

    rpos = s.find("return NoteDraft(", bpos)
    if rpos == -1:
        print("ERROR: could not find 'return NoteDraft(' after build_note")
        return 3

    # indentation for the return line
    line_start = s.rfind("\n", 0, rpos) + 1
    line_end = s.find("\n", line_start)
    if line_end == -1:
        line_end = len(s)
    ret_line = s[line_start:line_end]
    indent = ""
    for ch in ret_line:
        if ch in (" ", "\t"):
            indent += ch
        else:
            break

    bak = backup(F)
    print("BACKUP:", bak)
    print("INJECT_BEFORE_LINE=", s.count("\n", 0, rpos) + 1)

    inject = f"""
{indent}# {MARK} enforce: Evidence Used titles MUST contain dx term; auto-acquire if <3
{indent}try:
{indent}    import re, json, inspect, time
{indent}    from pathlib import Path
{indent}
{indent}    def _cc_norm(x: str) -> str:
{indent}        x = (x or "").lower()
{indent}        x = re.sub(r"\\s+", " ", x).strip()
{indent}        return x
{indent}
{indent}    def _cc_dx_terms(dx_text: str):
{indent}        dx = (dx_text or "").strip()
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
{indent}    def _cc_title_has_dx(title: str, terms):
{indent}        tn = _cc_norm(title)
{indent}        return any(_cc_norm(t) in tn for t in (terms or []))
{indent}
{indent}    # derive dx text from state (since NoteDraft has no working_diagnosis field here)
{indent}    _dx = ""
{indent}    for _a in ("working_diagnosis", "pathway_label", "pathway_id"):
{indent}        try:
{indent}            v = getattr(state, _a, "")
{indent}            if v:
{indent}                _dx = str(v).strip()
{indent}                break
{indent}        except Exception:
{indent}            pass
{indent}    if _dx and "_" in _dx and " " not in _dx and "(" not in _dx:
{indent}        _dx = _dx.replace("_", " ")
{indent}    _terms = _cc_dx_terms(_dx)
{indent}
{indent}    # normalize and STRICT title-filter evidence
{indent}    evidence = [ensure_evidence_dict(x) for x in (evidence or [])]
{indent}    if _terms:
{indent}        evidence = [e for e in evidence if _cc_title_has_dx(str(e.get("title") or ""), _terms)]
{indent}
{indent}    # if insufficient, trigger auto-acquire then attach from library by title match
{indent}    did_acq = False
{indent}    if _terms and len(evidence) < 3:
{indent}        try:
{indent}            from app.rag import auto_acquire as aa
{indent}            fn = getattr(aa, "acquire_ingest_reindex", None)
{indent}            if callable(fn):
{indent}                sig = inspect.signature(fn)
{indent}                kwargs = {{"query": str(_terms[0]) + " guideline treatment"}}
{indent}                if "max_urls" in sig.parameters: kwargs["max_urls"] = 6
{indent}                if "force" in sig.parameters: kwargs["force"] = False
{indent}                if "allowed_domains" in sig.parameters:
{indent}                    kwargs["allowed_domains"] = ["nhs.uk","nice.org.uk","aafp.org","dailymed.nlm.nih.gov","cdc.gov","nih.gov","medlineplus.gov"]
{indent}                fn(**kwargs)
{indent}                did_acq = True
{indent}        except Exception:
{indent}            pass
{indent}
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
{indent}                        if _cc_title_has_dx(t, _terms):
{indent}                            evidence.append(ensure_evidence_dict({{"title": t, "url": u, "snippet": t[:240], "source": "library"}}))
{indent}                    except Exception:
{indent}                        continue
{indent}        except Exception:
{indent}            pass
{indent}
{indent}    # final strict gate + dedupe + cap to 5
{indent}    if _terms:
{indent}        evidence = [e for e in evidence if _cc_title_has_dx(str(e.get("title") or ""), _terms)]
{indent}    seen = set()
{indent}    out = []
{indent}    for e in evidence:
{indent}        k = (str(e.get("title") or ""), str(e.get("url") or ""))
{indent}        if k in seen:
{indent}            continue
{indent}        seen.add(k)
{indent}        out.append(e)
{indent}    evidence = out[:5]
{indent}
{indent}    # log for proof of trigger + terms
{indent}    try:
{indent}        Path("logs").mkdir(exist_ok=True)
{indent}        with open("logs/lastmile_dx_title_gate.jsonl","a",encoding="utf-8") as f:
{indent}            f.write(json.dumps({{"ts": time.time(), "dx": _dx, "terms": _terms, "did_acq": did_acq, "evidence_after": len(evidence)}}) + "\\n")
{indent}    except Exception:
{indent}        pass
{indent}except Exception:
{indent}    pass

"""

    s2 = s[:line_start] + inject + s[line_start:]
    F.write_text(s2, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
