from __future__ import annotations
import time, re
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_SET_DX_BEFORE_BUILDNOTE_V1"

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

    marker = "note = build_note(state)"
    pos = s.find(marker)
    if pos == -1:
        print("ERROR: could not find anchor:", marker)
        return 2

    line_start = s.rfind("\n", 0, pos) + 1
    indent = re.match(r"(\s*)", s[line_start:]).group(1)

    bak = backup(F)
    print("BACKUP:", bak)

    inject = f"""{indent}# {MARK}
{indent}try:
{indent}    import json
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
{indent}    # Try common keys first
{indent}    dx = (d.get("working_diagnosis") or d.get("pathway_label") or d.get("pathway_id") or "").strip()
{indent}    if not dx:
{indent}        # Heuristic: find any key that looks like routing
{indent}        for k,v in d.items():
{indent}            kl = str(k).lower()
{indent}            if any(t in kl for t in ("pathway","route","routing","selected","choice","decision")):
{indent}                if isinstance(v, str) and v.strip():
{indent}                    dx = v.strip()
{indent}                    break
{indent}                if isinstance(v, dict):
{indent}                    for kk in ("working_diagnosis","diagnosis","label","name","pathway_label"):
{indent}                        vv = v.get(kk)
{indent}                        if vv:
{indent}                            dx = str(vv).strip()
{indent}                            break
{indent}                    if dx:
{indent}                        break
{indent}                    pid = v.get("pathway_id") or v.get("id") or v.get("pathway")
{indent}                    if pid:
{indent}                        dx = str(pid).replace("_"," ").strip()
{indent}                        break
{indent}
{indent}    # Persist onto state if fields exist
{indent}    if dx:
{indent}        try: state.working_diagnosis = dx
{indent}        except Exception: pass
{indent}
{indent}    # Always log keys + dx so we stop guessing
{indent}    try:
{indent}        Path("logs").mkdir(exist_ok=True)
{indent}        with open("logs/sim_dx_before_buildnote.jsonl","a",encoding="utf-8") as f:
{indent}            f.write(json.dumps({{"ts": time.time(), "dx": dx, "state_keys": sorted(list(d.keys()))}}, default=str) + "\\n")
{indent}    except Exception:
{indent}        pass
{indent}
{indent}    # Fail fast: no dx means no dx-specific evidence retrieval possible
{indent}    if not dx:
{indent}        raise RuntimeError("Simulator: working diagnosis/pathway not present on state before build_note(); cannot run dx-specific auto-acquire.")
{indent}except Exception as e:
{indent}    print("\\n(Fatal) " + str(e))
{indent}    return
"""

    s2 = s[:line_start] + inject + s[line_start:]
    F.write_text(s2, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
