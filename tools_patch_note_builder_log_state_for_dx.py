from __future__ import annotations
import time
from pathlib import Path

F = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_LOG_STATE_FOR_DX_V1"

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
{indent}# {MARK}
{indent}try:
{indent}    import json, time
{indent}    from pathlib import Path
{indent}
{indent}    def _cc_get(obj, name, default=None):
{indent}        try:
{indent}            return getattr(obj, name)
{indent}        except Exception:
{indent}            return default
{indent}
{indent}    snap = {{}}
{indent}    snap["ts"] = time.time()
{indent}    # direct fields we expected
{indent}    for k in ["pathway_id","pathway_label","working_diagnosis","selected_pathway","route","routing","decision","pathway"]:
{indent}        snap[k] = _cc_get(state, k, None)
{indent}
{indent}    # if it's a pydantic model, dump keys
{indent}    dumped = None
{indent}    try:
{indent}        dumped = state.model_dump()
{indent}    except Exception:
{indent}        try:
{indent}            dumped = state.dict()
{indent}        except Exception:
{indent}            dumped = None
{indent}    if isinstance(dumped, dict):
{indent}        snap["state_keys"] = sorted(list(dumped.keys()))[:200]
{indent}        # pick routing-ish keys
{indent}        snap["routing_keys"] = [k for k in dumped.keys() if "path" in k.lower() or "route" in k.lower() or "decision" in k.lower()]
{indent}
{indent}    # nested candidates (common patterns)
{indent}    nested = {{}}
{indent}    for parent_name in ["route","routing","decision","selected_pathway","pathway"]:
{indent}        parent = snap.get(parent_name)
{indent}        if parent is None:
{indent}            continue
{indent}        try:
{indent}            nested[parent_name] = {{}}
{indent}            for child in ["id","pathway_id","label","name","diagnosis","working_diagnosis"]:
{indent}                nested[parent_name][child] = getattr(parent, child, None)
{indent}        except Exception:
{indent}            pass
{indent}    snap["nested"] = nested
{indent}
{indent}    Path("logs").mkdir(exist_ok=True)
{indent}    with open("logs/state_at_note_build.jsonl","a",encoding="utf-8") as f:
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
