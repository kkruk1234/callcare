from __future__ import annotations
import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")

HELPER = r'''
def _cc_filter_evidence_for_dx(evidence_list, dx_text: str, *, keep_max: int = 10):
    """
    Deterministic relevance filter:
    - Keep evidence that mentions dx in title/url/snippet
    - Also keep high-value med monographs (dailymed/medlineplus) ONLY if they contain dosing signals
    """
    dx = (dx_text or "").lower().strip()
    if not evidence_list:
        return evidence_list
    if not dx:
        return evidence_list[:keep_max]

    def has_dx(e):
        t = str(e.get("title") or "").lower()
        u = str(e.get("url") or "").lower()
        s = str(e.get("snippet") or "").lower()
        blob = " ".join([t, u, s[:500]])
        return dx in blob

    def is_dosing_monograph(e):
        u = str(e.get("url") or "").lower()
        s = str(e.get("snippet") or "").lower()
        if ("dailymed" in u) or ("medlineplus" in u):
            return any(k in s for k in [" mg", " mcg", "maximum", "max daily", "daily dose", "q6", "q8", "q12", "bid", "tid"])
        return False

    kept = []
    for e in evidence_list:
        if has_dx(e) or is_dosing_monograph(e):
            kept.append(e)
        if len(kept) >= keep_max:
            break

    # Fallback: if filter becomes too strict, keep original top few rather than emptying evidence.
    if len(kept) >= 2:
        return kept
    return evidence_list[:keep_max]
'''

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_FILTER_PATCH_{ts}")
    bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return bak

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found")
        return 1
    src = NB.read_text(encoding="utf-8")
    bak = backup(NB)
    print("BACKUP:", bak)

    if "_cc_filter_evidence_for_dx" not in src:
        src = src + "\n\n" + HELPER + "\n"

    # Inject filter immediately before LLM call.
    llm_call = re.search(r"\n(\s*).*llm_note_writer", src) or re.search(r"\n(\s*).*write_note", src)
    if not llm_call:
        print("ERROR: cannot locate LLM call site")
        NB.write_text(src, encoding="utf-8")
        return 2

    indent = llm_call.group(1)

    # Identify evidence variable name (same conservative approach)
    m = re.search(r"\n(\s*)(evidence|evidence_list|evidence_refs)\s*=\s*\[", src)
    if not m:
        print("ERROR: cannot find evidence list assignment")
        NB.write_text(src, encoding="utf-8")
        return 3
    ev = m.group(2)

    if "CallCare off-topic evidence filter" not in src:
        inject = (
            f"\n{indent}# CallCare off-topic evidence filter\n"
            f"{indent}try:\n"
            f"{indent}    _dx = str(getattr(note, 'diagnosis', '') or getattr(note, 'working_diagnosis', '') or getattr(note, 'pathway_id', '') or '')\n"
            f"{indent}    {ev} = _cc_filter_evidence_for_dx({ev}, _dx, keep_max=10)\n"
            f"{indent}except Exception:\n"
            f"{indent}    pass\n"
        )
        src = src[:llm_call.start()] + inject + src[llm_call.start():]

    NB.write_text(src, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
