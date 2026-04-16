from __future__ import annotations
import time
from pathlib import Path

F = Path("app/clinical/note_builder.py")
MARK = "CALLCARE_DX_FROM_DECISION_V1"

def backup(path: Path) -> Path:
    ts=time.strftime("%Y%m%d_%H%M%S")
    bak=path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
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

    # Patch the existing injected block "CALLCARE_DX_TITLE_GATE_V2" (if present),
    # otherwise inject a small dx-derivation helper right before return NoteDraft.
    bpos = s.find("def build_note")
    if bpos == -1:
        print("ERROR: could not find 'def build_note'")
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
    print("PATCH_AT_LINE=", s.count("\n", 0, rpos) + 1)

    inject = f"""
{indent}# {MARK} derive dx from state.decision (model_dump/dict) for evidence gating + auto-acquire
{indent}try:
{indent}    import json, time
{indent}    from pathlib import Path
{indent}
{indent}    def _cc_state_dump(st):
{indent}        try:
{indent}            return st.model_dump()
{indent}        except Exception:
{indent}            try:
{indent}                return st.dict()
{indent}            except Exception:
{indent}                return None
{indent}
{indent}    _dump = _cc_state_dump(state)
{indent}    _decision = None
{indent}    if isinstance(_dump, dict):
{indent}        _decision = _dump.get("decision")
{indent}
{indent}    # Extract dx string from decision (dict or string)
{indent}    _dx_from_decision = ""
{indent}    if isinstance(_decision, str):
{indent}        _dx_from_decision = _decision
{indent}    elif isinstance(_decision, dict):
{indent}        for k in ("working_diagnosis","diagnosis","label","name","pathway_label"):
{indent}            v = _decision.get(k)
{indent}            if v:
{indent}                _dx_from_decision = str(v)
{indent}                break
{indent}        if not _dx_from_decision:
{indent}            # fallback: id/pathway_id -> turn underscores into spaces
{indent}            pid = _decision.get("pathway_id") or _decision.get("id") or _decision.get("pathway")
{indent}            if pid:
{indent}                _dx_from_decision = str(pid).replace("_"," ")
{indent}
{indent}    # Mirror onto state if those fields exist (so other code can use them)
{indent}    try:
{indent}        if _dx_from_decision:
{indent}            if getattr(state, "working_diagnosis", None) in (None, "", "None"):
{indent}                state.working_diagnosis = _dx_from_decision
{indent}    except Exception:
{indent}        pass
{indent}    try:
{indent}        if isinstance(_decision, dict):
{indent}            pid = _decision.get("pathway_id") or _decision.get("id") or _decision.get("pathway")
{indent}            if pid and getattr(state, "pathway_id", None) in (None, "", "None"):
{indent}                state.pathway_id = str(pid)
{indent}    except Exception:
{indent}        pass
{indent}
{indent}    # Log what we found
{indent}    try:
{indent}        Path("logs").mkdir(exist_ok=True)
{indent}        with open("logs/dx_from_decision.jsonl","a",encoding="utf-8") as f:
{indent}            f.write(json.dumps({{"ts": time.time(), "decision_type": str(type(_decision)), "decision": _decision, "dx_from_decision": _dx_from_decision}} , default=str) + "\\n")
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
