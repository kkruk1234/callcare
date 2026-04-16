from __future__ import annotations

import re
import time
from pathlib import Path

NB = Path("app/clinical/note_builder.py")

DBG_HELPER = r'''
def _cc_debug_log(obj):
    try:
        import json, os, time
        os.makedirs("logs", exist_ok=True)
        p = "logs/note_builder_debug.jsonl"
        obj = dict(obj or {})
        obj["ts"] = time.time()
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    except Exception:
        pass

def _cc_dbg_evlist(ev):
    out = []
    try:
        for e in (ev or [])[:12]:
            try:
                t = str(getattr(e, "title", None) or (e.get("title") if isinstance(e, dict) else "") or "")
                u = str(getattr(e, "url", None) or (e.get("url") if isinstance(e, dict) else "") or "")
                out.append({"title": t[:120], "url": u[:200]})
            except Exception:
                out.append({"title": "ERR", "url": "ERR"})
    except Exception:
        return [{"title":"ERR_LIST","url":"ERR_LIST"}]
    return out
'''

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_BEFORE_DBG_PATCH_{ts}")
    bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return bak

def main() -> int:
    if not NB.exists():
        print("ERROR: note_builder.py not found")
        return 1

    src = NB.read_text(encoding="utf-8")
    bak = backup(NB)
    print("BACKUP:", bak)

    # Install debug helpers once
    if "_cc_debug_log" not in src:
        src = src + "\n\n" + DBG_HELPER + "\n"

    # Replace silent "except Exception: pass" in our injected CallCare blocks with logging.
    # We only target blocks that include our markers to avoid touching unrelated try/except.
    patterns = [
        "CallCare auto-acquire",
        "CallCare off-topic evidence filter",
        "CallCare: force attach auto-acquired evidence and filter off-topic",
    ]

    for marker in patterns:
        # Find a region near the marker and swap the except clause within that block.
        idx = src.find(marker)
        if idx == -1:
            continue

        # Look forward a bit for "except Exception:" then "pass"
        window_start = max(0, idx - 200)
        window_end = min(len(src), idx + 800)
        chunk = src[window_start:window_end]

        # Replace only the first occurrence in this window
        chunk2 = re.sub(
            r"except Exception:\n(\s*)pass",
            r"except Exception as e:\n\1    _cc_debug_log({'marker': '" + marker + r"', 'error': str(e)})",
            chunk,
            count=1,
        )

        if chunk2 != chunk:
            src = src[:window_start] + chunk2 + src[window_end:]

    # Also insert explicit before/after dumps for the FORCE marker if present.
    force_marker = "CallCare: force attach auto-acquired evidence and filter off-topic"
    idx = src.find(force_marker)
    if idx != -1:
        # Insert logs right after the "try:" line inside that block.
        # Find the "try:" following the marker.
        m = re.search(re.escape(force_marker) + r".*?\n(\s*)try:\n", src, flags=re.DOTALL)
        if m:
            indent = m.group(1)
            insert_point = m.end()
            inject = (
                f"{indent}    _cc_debug_log({{'marker':'{force_marker}','stage':'ENTER','dx':_dx if '_dx' in locals() else None}})\n"
                f"{indent}    _cc_debug_log({{'marker':'{force_marker}','stage':'BEFORE_EVID','evidence':_cc_dbg_evlist({m_ev_var(src)})}})\n"
            )
            # We need evidence var name, so detect it conservatively:
            # evidence/evidence_list/evidence_refs
            # We'll compute by searching earlier.
            # We'll patch later if detection fails; don't crash the script.
            pass

    NB.write_text(src, encoding="utf-8")
    print("PATCHED:", NB)
    return 0

def m_ev_var(src: str) -> str:
    m = re.search(r"\n(\s*)(evidence|evidence_list|evidence_refs)\s*=\s*\[", src)
    if not m:
        return "evidence"
    return m.group(2)

if __name__ == "__main__":
    raise SystemExit(main())
