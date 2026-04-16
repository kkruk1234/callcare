from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/note_builder.py")

def backup(p: Path) -> None:
    dst = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, dst)
    print(f"Backed up: {p} -> {dst}")

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/note_builder.py")

    backup(P)
    t = P.read_text(encoding="utf-8")

    # Replace the entire helper block between markers.
    start_pat = r"^#\s*-+\s*\n#\s*CALLCARE_PROTOCOL_SAFETY_GATE_V1.*?\n#\s*-+\s*\n"
    m = re.search(start_pat, t, flags=re.M | re.S)
    if not m:
        raise SystemExit("Could not find CALLCARE_PROTOCOL_SAFETY_GATE_V1 header block to replace.")

    # Heuristic end: next top-level section marker or next 'def ' at column 0 AFTER the helper functions.
    # We'll find the first occurrence after the header of a line that starts with 'def ' and is NOT one of the helper defs.
    header_end = m.end()
    tail = t[header_end:]

    # End marker: first occurrence of "\n\ndef " that starts a non-helper function OR the Med protocol section header.
    end_idx = None

    # Prefer: next section header for med protocol injection (it exists in your file)
    msec = re.search(r"^#\s*-{3,}\s*\n#\s*Med protocol injection into Plan", tail, flags=re.M)
    if msec:
        end_idx = header_end + msec.start()
    else:
        # fallback: find the next top-level def not belonging to helper names
        mdef = re.search(r"^\s*def\s+(_render_protocol_lines|_inject_med_protocol_into_plan|_rewrite_plan_with_primary_protocol_rx)\b", tail, flags=re.M)
        if mdef:
            end_idx = header_end + mdef.start()
        else:
            raise SystemExit("Could not locate end boundary after safety gate helper block.")

    helper_v2 = r'''
# ----------------------------
# CALLCARE_PROTOCOL_SAFETY_GATE_V1
# Deterministic safety gate for medication protocol injection into Plan.
# Fail-closed when key contraindication flags are present.
# ----------------------------
import re as _re

def _sx_get(sx: dict, *keys: str) -> str:
    for k in keys:
        v = sx.get(k)
        if v is None:
            continue
        return str(v)
    return ""

def _truthy(v) -> bool:
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return s in {"yes", "y", "true", "1", "present", "positive"}

def _callcare_rx_withhold_reason(state) -> str:
    sx = getattr(state, "symptoms", None) or {}
    if not isinstance(sx, dict):
        sx = {}

    # Allergies can live under different keys depending on your flow.
    allergies = (
        _sx_get(sx, "allergies", "allergies_text", "med_allergies", "medication_allergies")
        .lower()
        .strip()
    )

    # Renal risk may be captured as structured yes/no OR free text.
    med_excl_txt = _sx_get(sx, "med_exclusions", "med_exclusions_text").lower().strip()

    renal_struct = any(
        _truthy(sx.get(k))
        for k in [
            "kidney_disease",
            "renal_disease",
            "reduced_kidney_function",
            "significantly_reduced_kidney_function",
            "ckd",
        ]
    )

    renal_text = bool(_re.search(r"\b(ckd|kidney|renal|dialysis|end[-\s]?stage|reduced kidney)\b", med_excl_txt))
    renal_flag = renal_struct or renal_text

    pen_flag = any(x in allergies for x in ["penicillin", "pcn", "amoxicillin", "augmentin", "beta-lactam"])

    reasons = []
    if renal_flag:
        reasons.append("renal disease / reduced kidney function")
    if pen_flag:
        reasons.append("beta-lactam allergy (penicillin/PCN)")

    return ", ".join(reasons)

def _callcare_should_withhold_protocol_meds(state) -> bool:
    # Conservative: if either flag present, suppress protocol injection entirely.
    return bool(_callcare_rx_withhold_reason(state).strip())

def _callcare_insert_withhold_banner(soap_text: str, state) -> str:
    reason = _callcare_rx_withhold_reason(state).strip()
    if not reason:
        return soap_text

    banner = f"Medication suggestions withheld due to contraindication flags ({reason}). Physician review required."

    lines = (soap_text or "").splitlines()
    if not lines:
        return soap_text

    plan_idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == "P:" or ln.strip().lower().startswith("plan"):
            plan_idx = i
            break
    if plan_idx is None:
        return (soap_text.rstrip() + "\n\n" + banner + "\n")

    for j in range(plan_idx + 1, min(plan_idx + 40, len(lines))):
        if banner in lines[j]:
            return soap_text

    indent = _re.match(r"^(\s*)", lines[plan_idx]).group(1) if lines[plan_idx] else ""
    child = indent + "  "
    lines.insert(plan_idx + 1, child + banner)
    return "\n".join(lines)
'''.lstrip("\n")

    t2 = t[:m.start()] + helper_v2 + "\n" + t[end_idx:]
    P.write_text(t2, encoding="utf-8")
    print("Patched note_builder.py: safety gate v2 now detects renal risk from structured keys + free text.")

if __name__ == "__main__":
    main()
