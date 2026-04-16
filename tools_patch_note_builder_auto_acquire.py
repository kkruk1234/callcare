from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(".").resolve()
NB = ROOT / "app" / "clinical" / "note_builder.py"

INJECT_IMPORT = "from app.clinical.evidence_utils import ensure_evidence_dict\n"

INJECT_BLOCK = r'''
def _cc_evidence_sufficiency_flags(evidence_list, dx_text: str):
    """
    General, deterministic sufficiency detector.
    Returns (need_dx_more, need_treatment_more, need_dosing_more).
    """
    dx = (dx_text or "").lower().strip()
    if not dx:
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
        if dx and dx in blob:
            dx_hits += 1

        # dosing signals (general)
        if any(k in blob for k in [" mg", " mcg", " g/", " qd", " bid", " tid", " q6", " q8", " q12", "max daily", "maximum daily", "daily dose"]):
            dosing_hits += 1

        # treatment signals (general)
        if any(k in blob for k in ["treat", "therapy", "management", "guideline", "recommend", "first-line", "first line"]):
            treat_hits += 1

    need_dx_more = dx_hits < 3
    need_dosing_more = dosing_hits < 1
    need_treatment_more = treat_hits < 1

    return (need_dx_more, need_treatment_more, need_dosing_more)


def _cc_merge_evidence(existing, incoming, *, max_total: int = 10):
    seen = set()
    out = []
    for e in (existing or []):
        e2 = ensure_evidence_dict(e)
        key = (str(e2.get("url") or ""), str(e2.get("title") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(e2)
        if len(out) >= max_total:
            return out
    for e in (incoming or []):
        e2 = ensure_evidence_dict(e)
        key = (str(e2.get("url") or ""), str(e2.get("title") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(e2)
        if len(out) >= max_total:
            break
    return out


def _cc_auto_acquire_if_needed(evidence_list, dx_text: str):
    """
    Time-bounded auto-acquire that improves the CURRENT call by attaching freshly ingested docs directly.
    No FAISS rebuild here.
    """
    try:
        from app.rag.auto_acquire_fast import acquire_ingest_attach
    except Exception:
        return evidence_list

    need_dx_more, need_treat_more, need_dose_more = _cc_evidence_sufficiency_flags(evidence_list, dx_text)

    if not (need_dx_more or need_treat_more or need_dose_more):
        return evidence_list

    # Strict time budget to avoid freezing calls
    time_budget = 8.0

    acquired_docs = []

    if need_dx_more or need_treat_more:
        q1 = f"{dx_text} guideline treatment management"
        r1 = acquire_ingest_attach(query=q1, max_urls=4, time_budget_sec=time_budget)
        acquired_docs.extend(r1.ingested_docs or [])

    if need_dose_more:
        q2 = f"{dx_text} ibuprofen dosing naproxen dosing adult maximum daily dose"
        r2 = acquire_ingest_attach(query=q2, max_urls=4, time_budget_sec=time_budget)
        acquired_docs.extend(r2.ingested_docs or [])

    # Convert ingested docs into evidence dicts (schema-safe)
    incoming = []
    for d in acquired_docs:
        # tolerate various doc-handle shapes
        title = d.get("title") or d.get("doc_title") or ""
        url = d.get("url") or d.get("source_url") or ""
        text = d.get("text") or d.get("content") or d.get("snippet") or ""
        incoming.append({"title": title, "url": url, "snippet": (text or "")[:360], "source": d.get("source") or "auto_acquire"})

    return _cc_merge_evidence(evidence_list, incoming, max_total=10)
'''

def backup_file(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_AUTO_ACQUIRE_PATCH_{ts}")
    bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return bak

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found at", NB)
        return 1

    src = NB.read_text(encoding="utf-8")

    bak = backup_file(NB)
    print("BACKUP:", bak)

    # Ensure import exists once
    if INJECT_IMPORT not in src:
        # Insert near top after other imports
        m = re.search(r"(^import .*$|^from .*$)", src, flags=re.MULTILINE)
        if not m:
            print("ERROR: could not find import section to inject into")
            return 1
        insert_at = m.end()
        src = src[:insert_at] + "\n" + INJECT_IMPORT + src[insert_at:]

    # Add helper block once (near other helpers)
    if "_cc_auto_acquire_if_needed" not in src:
        src = src + "\n\n" + INJECT_BLOCK + "\n"

    # Wire it in:
    # We do a conservative injection: after the main evidence list is assembled but before LLM call.
    # We search for a common pattern: a variable named evidence or evidence_refs or evidence_list.
    # If your file uses a different variable, this script will refuse to apply rather than guessing.
    candidates = [
        r"\n(\s*)(evidence)\s*=\s*\[",
        r"\n(\s*)(evidence_list)\s*=\s*\[",
        r"\n(\s*)(evidence_refs)\s*=\s*\[",
    ]

    found_var = None
    for pat in candidates:
        m = re.search(pat, src)
        if m:
            found_var = m.group(2)
            break

    if not found_var:
        print("ERROR: could not find evidence list variable assignment pattern. No changes applied beyond helper install.")
        NB.write_text(src, encoding="utf-8")
        return 2

    # Now find the first call to the LLM writer and inject right before it.
    # Pattern: llm_note_writer or write_note(...) call is typically present.
    llm_call = re.search(r"\n(\s*).*llm_note_writer", src)
    if not llm_call:
        llm_call = re.search(r"\n(\s*).*write_note", src)
    if not llm_call:
        print("ERROR: could not locate LLM call site; refusing to inject wiring.")
        NB.write_text(src, encoding="utf-8")
        return 3

    indent = llm_call.group(1)
    injection = (
        f"\n{indent}# CallCare auto-acquire: time-bounded enrichment when evidence is insufficient\n"
        f"{indent}try:\n"
        f"{indent}    {found_var} = _cc_auto_acquire_if_needed({found_var}, dx_text=str(getattr(note, 'diagnosis', '') or getattr(note, 'working_diagnosis', '') or ''))\n"
        f"{indent}except Exception:\n"
        f"{indent}    pass\n"
    )

    # Only inject once
    if "CallCare auto-acquire: time-bounded enrichment" not in src:
        src = src[:llm_call.start()] + injection + src[llm_call.start():]

    NB.write_text(src, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
