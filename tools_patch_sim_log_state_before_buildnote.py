from __future__ import annotations
import time, json, re
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_LOG_STATE_BEFORE_BUILDNOTE_V1"

def backup(path: Path) -> Path:
    ts=time.strftime("%Y%m%d_%H%M%S")
    bak=path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: simulate_text_call.py not found")
        return 1

    s = F.read_text(encoding="utf-8", errors="ignore")
    if MARK in s:
        print("Already patched; no changes.")
        return 0

    anchor = "note = build_note(state)"
    pos = s.find(anchor)
    if pos == -1:
        print("ERROR: could not find anchor:", anchor)
        return 2

    line_start = s.rfind("\n", 0, pos) + 1
    indent = re.match(r"(\s*)", s[line_start:]).group(1)

    bak = backup(F)
    print("BACKUP:", bak)

    inject = f"""{indent}# {MARK}
{indent}try:
{indent}    import json, time
{indent}    from pathlib import Path
{indent}
{indent}    def _cc_dump(st):
{indent}        try:
{indent}            return st.model_dump()
{indent}        except Exception:
{indent}            try:
{indent}                return st.dict()
{indent}            except Exception:
{indent}                return {{}}
{indent}
{indent}    d = _cc_dump(state) or {{}}
{indent}    sx = d.get("symptoms")
{indent}    sx_keys = sorted(list(sx.keys())) if isinstance(sx, dict) else None
{indent}    pw = None
{indent}    if isinstance(sx, dict):
{indent}        pw = sx.get("_pathway") or sx.get("pathway") or sx.get("route") or sx.get("routing")
{indent}
{indent}    snap = {{
{indent}        "ts": time.time(),
{indent}        "state_keys": sorted(list(d.keys())),
{indent}        "pathway_id": d.get("pathway_id"),
{indent}        "pathway_label": d.get("pathway_label"),
{indent}        "working_diagnosis": d.get("working_diagnosis"),
{indent}        "decision": d.get("decision"),
{indent}        "symptoms_type": str(type(sx)),
{indent}        "symptoms_keys": sx_keys,
{indent}        "_pathway_obj": pw,
{indent}    }}
{indent}
{indent}    Path("logs").mkdir(exist_ok=True)
{indent}    with open("logs/state_before_buildnote.jsonl","a",encoding="utf-8") as f:
{indent}        f.write(json.dumps(snap, default=str) + "\\n")
{indent}except Exception:
{indent}    pass

"""
    s2 = s[:line_start] + inject + s[line_start:]
    F.write_text(s2, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
