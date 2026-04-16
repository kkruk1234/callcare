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

def insert_helper_once(t: str) -> str:
    if "CALLCARE_PROTOCOL_SAFETY_GATE_V1" in t:
        return t

    helper = r'''
# ----------------------------
# CALLCARE_PROTOCOL_SAFETY_GATE_V1
# Deterministic safety gate for medication protocol injection into Plan.
# Fail-closed when key contraindication flags are present.
# ----------------------------
import re as _re

def _callcare_rx_withhold_reason(state) -> str:
    sx = getattr(state, "symptoms", None) or {}
    if not isinstance(sx, dict):
        sx = {}

    allergies = str(sx.get("allergies") or sx.get("allergies_text") or "").lower()
    med_excl  = str(sx.get("med_exclusions") or "").lower()

    renal_flag = bool(_re.search(r"\b(ckd|kidney|renal|dialysis|end[-\s]?stage|reduced kidney)\b", med_excl))
    pen_flag = ("penicillin" in allergies) or ("amoxicillin" in allergies) or ("augmentin" in allergies) or ("beta-lactam" in allergies)

    reasons = []
    if renal_flag:
        reasons.append("renal disease")
    if pen_flag:
        reasons.append("beta-lactam allergy (penicillin)")

    return ", ".join(reasons)

def _callcare_should_withhold_protocol_meds(state) -> bool:
    # Conservative: if either flag present, we suppress protocol injection entirely.
    # (We can later implement filtered alternates deterministically.)
    return bool(_callcare_rx_withhold_reason(state).strip())

def _callcare_insert_withhold_banner(soap_text: str, state) -> str:
    reason = _callcare_rx_withhold_reason(state).strip()
    if not reason:
        return soap_text

    banner = f"Medication suggestions withheld due to contraindication flags ({reason}). Physician review required."

    # Insert into Plan section if possible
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

    # Avoid duplicate banner
    for j in range(plan_idx + 1, min(plan_idx + 40, len(lines))):
        if banner in lines[j]:
            return soap_text

    indent = _re.match(r"^(\s*)", lines[plan_idx]).group(1) if lines[plan_idx] else ""
    child = indent + "  "
    lines.insert(plan_idx + 1, child + banner)
    return "\n".join(lines)
'''.lstrip("\n")

    # Put helper near the med protocol section header if present
    m = re.search(r"^#\s*-{3,}\s*\n#\s*Med protocol injection into Plan.*\n#\s*-{3,}\s*\n", t, flags=re.M)
    if m:
        insert_at = m.end()
        return t[:insert_at] + "\n" + helper + "\n" + t[insert_at:]

    # Otherwise insert after imports block (first blank line)
    m2 = re.search(r"\n\n", t)
    insert_at = m2.end() if m2 else 0
    return t[:insert_at] + helper + "\n" + t[insert_at:]


def patch_inject_protocol(t: str) -> str:
    # Anchor inside _inject_med_protocol_into_plan: after "if not isinstance(protocol, dict) or not protocol: return soap_text"
    if "_inject_med_protocol_into_plan" not in t:
        raise SystemExit("Could not find _inject_med_protocol_into_plan in note_builder.py")

    pat = re.compile(
        r"(def\s+_inject_med_protocol_into_plan\(soap_text:\s*str,\s*state:\s*CallState\)\s*->\s*str:\s*\n(?:.*\n){0,80}?\s*protocol,\s*_reason\s*=\s*load_med_protocol_for_state\(state\)\s*\n\s*if\s+not\s+isinstance\(protocol,\s*dict\)\s+or\s+not\s+protocol:\s*\n\s*return\s+soap_text\s*\n)",
        re.M
    )
    m = pat.search(t)
    if not m:
        raise SystemExit("Could not locate protocol load block inside _inject_med_protocol_into_plan (pattern mismatch).")

    block = m.group(1)
    if "CALLCARE_PROTOCOL_SAFETY_GATE_V1" in block:
        return t

    inject = (
        block
        + '        # CALLCARE_PROTOCOL_SAFETY_GATE_V1: withhold protocol meds if contraindication flags present\n'
          '        if _callcare_should_withhold_protocol_meds(state):\n'
          '            return _callcare_insert_withhold_banner(soap_text, state)\n\n'
    )
    return t[:m.start(1)] + inject + t[m.end(1):]


def patch_primary_rx_rewrite(t: str) -> str:
    # Insert an early safety return at top of _rewrite_plan_with_primary_protocol_rx
    pat = re.compile(r"(def\s+_rewrite_plan_with_primary_protocol_rx\(soap_text:\s*str,\s*state:\s*CallState\)\s*->\s*str:\s*\n\s*\"\"\".*?\"\"\"\s*\n)", re.S | re.M)
    m = pat.search(t)
    if not m:
        raise SystemExit("Could not locate _rewrite_plan_with_primary_protocol_rx docstring block.")

    head = m.group(1)
    if "CALLCARE_PROTOCOL_SAFETY_GATE_V1" in head:
        return t

    add = head + (
        "    # CALLCARE_PROTOCOL_SAFETY_GATE_V1: withhold primary Rx suggestion if contraindication flags present\n"
        "    if _callcare_should_withhold_protocol_meds(state):\n"
        "        return _callcare_insert_withhold_banner(soap_text, state)\n\n"
    )
    return t[:m.start(1)] + add + t[m.end(1):]


def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/note_builder.py")

    backup(P)
    t = P.read_text(encoding="utf-8")

    t = insert_helper_once(t)
    t = patch_inject_protocol(t)
    t = patch_primary_rx_rewrite(t)

    P.write_text(t, encoding="utf-8")
    print("Patched note_builder.py: deterministic contraindication safety gate added to protocol + primary Rx injection.")

if __name__ == "__main__":
    main()
