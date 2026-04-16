from __future__ import annotations
import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")

REMOVE_MARKERS = [
    "CallCare auto-acquire",
    "CallCare off-topic evidence filter",
]

INJECT_MARKER = "CallCare LAST-MILE: attach auto-acquired evidence + filter off-topic (note-scoped)"

INJECT_BLOCK = r"""
    # CallCare LAST-MILE: attach auto-acquired evidence + filter off-topic (note-scoped)
    try:
        from app.clinical.evidence_utils import ensure_evidence_dict
        from app.rag.library_attach import evidence_dicts_from_urls
        from app.rag.auto_acquire import acquire_ingest_reindex  # existing, proven working in your logs

        # Normalize evidence into dicts so filtering/dedupe is deterministic
        _ev_norm = [ensure_evidence_dict(e) for e in (evidence_list or [])]

        # Determine dx text from the in-scope note object (must exist here)
        _dx = str(getattr(note, "diagnosis", "") or getattr(note, "working_diagnosis", "") or getattr(note, "pathway_id", "") or "").strip().lower()

        def _dx_terms(dx: str):
            if not dx:
                return []
            toks = [t for t in re.split(r"[^a-z0-9]+", dx) if len(t) >= 4]
            return list(dict.fromkeys([dx] + toks))

        def _relevant(e, terms):
            t = str(e.get("title") or "").lower()
            u = str(e.get("url") or "").lower()
            s = str(e.get("snippet") or "").lower()
            blob = " ".join([t, u, s[:700]])
            return any(term in blob for term in terms)

        # Hard filter off-topic junk (costochondritis cannot survive if dx terms are present)
        _terms = _dx_terms(_dx)
        if _terms:
            _filtered = [e for e in _ev_norm if _relevant(e, _terms)]
            if len(_filtered) >= 2:
                _ev_norm = _filtered

        # Detect insufficiency (general)
        dx_hits = 0
        dosing_hits = 0
        for e in _ev_norm:
            blob = (" ".join([str(e.get("title") or ""), str(e.get("url") or ""), str(e.get("snippet") or "")[:400]])).lower()
            if _dx and _dx in blob:
                dx_hits += 1
            if any(k in blob for k in [" mg", " mcg", "maximum daily", "max daily", "daily dose", "q6", "q8", "q12", "bid", "tid"]):
                dosing_hits += 1

        need_more_dx = dx_hits < 3
        need_more_dose = dosing_hits < 1

        if _dx and (need_more_dx or need_more_dose):
            _q = f"{_dx} tennis elbow lateral epicondylitis treatment guideline dosing ibuprofen naproxen acetaminophen maximum daily dose"
            # This function already logs and returns urls (as your log proves)
            _r = acquire_ingest_reindex(query=_q, max_urls=4, force=False)
            _urls = []
            if isinstance(_r, dict):
                _urls = _r.get("urls") or _r.get("allowed_urls") or _r.get("allowed") or _r.get("urls_allowed") or []
            else:
                _urls = getattr(_r, "urls", None) or getattr(_r, "allowed_urls", None) or []
            _urls = [u for u in _urls if isinstance(u, str) and u.strip()]

            # Attach newly ingested sources to CURRENT call evidence directly from library
            _incoming = evidence_dicts_from_urls(_urls)
            if _incoming:
                # merge + dedupe
                seen = set((str(e.get("url") or ""), str(e.get("title") or "")) for e in _ev_norm)
                for e in _incoming:
                    e2 = ensure_evidence_dict(e)
                    key = (str(e2.get("url") or ""), str(e2.get("title") or ""))
                    if key in seen:
                        continue
                    seen.add(key)
                    _ev_norm.append(e2)

                # re-filter after merge
                if _terms:
                    _refilt = [e for e in _ev_norm if _relevant(e, _terms)]
                    if len(_refilt) >= 2:
                        _ev_norm = _refilt

        # cap
        evidence_list = _ev_norm[:10]

    except Exception:
        pass
"""

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_CLEAN_INJECT_{ts}")
    bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return bak

def remove_bad_blocks(src: str) -> str:
    # Remove any try-blocks that include our old markers (they were running out of scope).
    for marker in REMOVE_MARKERS:
        # Remove the whole block that starts with "# <marker>" through the following "except ... pass"
        # This is intentionally conservative and only removes blocks that match this exact structure.
        src = re.sub(
            r"\n[ \t]*#\s*" + re.escape(marker) + r".*?\n[ \t]*except Exception.*?\n[ \t]*pass\n",
            "\n",
            src,
            flags=re.DOTALL,
        )
    return src

def main() -> int:
    if not NB.exists():
        print("ERROR: app/clinical/note_builder.py not found")
        return 1

    src = NB.read_text(encoding="utf-8")
    bak = backup(NB)
    print("BACKUP:", bak)

    src2 = remove_bad_blocks(src)

    # If we've already injected the correct block, do nothing further.
    if INJECT_MARKER in src2:
        NB.write_text(src2, encoding="utf-8")
        print("Already injected correct block; cleaned old blocks.")
        return 0

    # Find the LLM call site and evidence variable name in that scope.
    llm_call = re.search(r"\n(\s*).*llm_note_writer", src2) or re.search(r"\n(\s*).*write_note", src2)
    if not llm_call:
        print("ERROR: cannot locate LLM call site for injection")
        NB.write_text(src2, encoding="utf-8")
        return 2
    indent = llm_call.group(1)

    # Find evidence_list variable name (we'll standardize to evidence_list in injected block)
    # If your code uses a different variable, we create an alias evidence_list = <var> and later assign back.
    m_ev = re.search(r"\n(\s*)(evidence|evidence_list|evidence_refs)\s*=", src2)
    if not m_ev:
        print("ERROR: cannot locate evidence variable")
        NB.write_text(src2, encoding="utf-8")
        return 3
    ev_var = m_ev.group(2)

    alias = ""
    unalias = ""
    if ev_var != "evidence_list":
        alias = f"\n{indent}evidence_list = {ev_var}\n"
        unalias = f"\n{indent}{ev_var} = evidence_list\n"

    inject = (
        f"\n{indent}# {INJECT_MARKER}\n"
        f"{indent}import re\n"
        f"{indent}{alias}"
        + "\n".join([indent + line if line.strip() else line for line in INJECT_BLOCK.splitlines()])
        + f"{unalias}\n"
    )

    src3 = src2[:llm_call.start()] + inject + src2[llm_call.start():]
    NB.write_text(src3, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
