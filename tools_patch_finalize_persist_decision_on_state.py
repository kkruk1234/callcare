from __future__ import annotations
import time
from pathlib import Path

F = Path("app/clinical/finalize.py")
MARK = "CALLCARE_PERSIST_DECISION_ON_STATE_V1"

def backup(path: Path) -> Path:
    ts=time.strftime("%Y%m%d_%H%M%S")
    bak=path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: finalize.py not found")
        return 1

    s = F.read_text(encoding="utf-8", errors="ignore")
    if MARK in s:
        print("Already patched; no changes.")
        return 0

    # Find finalize() and then find the first build_note call after it
    fpos = s.find("def finalize")
    if fpos == -1:
        print("ERROR: could not find 'def finalize' in finalize.py")
        return 2

    # Prefer build_note_with_reason if present, else build_note(
    call_pos = s.find("build_note_with_reason(", fpos)
    call_name = "build_note_with_reason("
    if call_pos == -1:
        call_pos = s.find("build_note(", fpos)
        call_name = "build_note("
    if call_pos == -1:
        print("ERROR: could not find build_note_with_reason( or build_note( after finalize()")
        return 3

    # Determine indentation of the call line
    line_start = s.rfind("\n", 0, call_pos) + 1
    line_end = s.find("\n", line_start)
    if line_end == -1:
        line_end = len(s)
    call_line = s[line_start:line_end]
    indent = ""
    for ch in call_line:
        if ch in (" ", "\t"):
            indent += ch
        else:
            break

    bak = backup(F)
    print("BACKUP:", bak)
    print("PATCH_BEFORE_LINE=", s.count("\n", 0, call_pos) + 1)
    print("CALL_SITE_LINE=", call_line.strip())

    inject = f"""
{indent}# {MARK}
{indent}try:
{indent}    import json, time
{indent}    from pathlib import Path
{indent}
{indent}    # Try to infer the chosen pathway/diagnosis from locals() at finalize() time.
{indent}    _cc_locals = dict(locals())
{indent}    _pid = None
{indent}    _label = None
{indent}
{indent}    # Common local var names
{indent}    for k in ("pathway_id","selected_pathway_id","chosen_pathway_id","route_id","pathway"):
{indent}        if k in _cc_locals and _cc_locals.get(k):
{indent}            _pid = _cc_locals.get(k)
{indent}            break
{indent}
{indent}    for k in ("pathway_label","selected_pathway_label","chosen_pathway_label","label","diagnosis","working_diagnosis"):
{indent}        if k in _cc_locals and _cc_locals.get(k):
{indent}            _label = _cc_locals.get(k)
{indent}            break
{indent}
{indent}    # Common object var names that may carry id/label
{indent}    for k in ("selected","choice","decision","route","routing","match","best","result"):
{indent}        obj = _cc_locals.get(k)
{indent}        if obj is None:
{indent}            continue
{indent}        try:
{indent}            if _pid is None:
{indent}                _pid = getattr(obj, "pathway_id", None) or getattr(obj, "id", None) or getattr(obj, "pathway", None)
{indent}        except Exception:
{indent}            pass
{indent}        try:
{indent}            if _label is None:
{indent}                _label = getattr(obj, "label", None) or getattr(obj, "name", None) or getattr(obj, "diagnosis", None) or getattr(obj, "working_diagnosis", None)
{indent}        except Exception:
{indent}            pass
{indent}
{indent}    # Normalize to strings
{indent}    if _pid is not None:
{indent}        _pid = str(_pid)
{indent}    if _label is not None:
{indent}        _label = str(_label)
{indent}
{indent}    # Persist onto state (these fields already exist on CallState)
{indent}    if _pid or _label:
{indent}        try:
{indent}            state.decision = {{"pathway_id": _pid, "label": _label}}
{indent}        except Exception:
{indent}            pass
{indent}        try:
{indent}            if _pid:
{indent}                state.pathway_id = _pid
{indent}        except Exception:
{indent}            pass
{indent}        try:
{indent}            if _label:
{indent}                state.pathway_label = _label
{indent}        except Exception:
{indent}            pass
{indent}        try:
{indent}            wd = _label if _label else (_pid.replace("_"," ") if _pid else "")
{indent}            if wd:
{indent}                state.working_diagnosis = wd
{indent}        except Exception:
{indent}            pass
{indent}
{indent}    # Always log locals keys so we can target the exact variable if inference fails
{indent}    try:
{indent}        Path("logs").mkdir(exist_ok=True)
{indent}        with open("logs/finalize_decision_persist.jsonl","a",encoding="utf-8") as f:
{indent}            f.write(json.dumps({{"ts": time.time(), "pid": _pid, "label": _label, "locals_keys": sorted(list(_cc_locals.keys()))[:200]}}, default=str) + "\\n")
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
