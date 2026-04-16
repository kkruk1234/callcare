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

    if "CALLCARE_LAST_MILE_RX_ENFORCER_V1" in t:
        print("Already patched. No changes.")
        return

    helper = r'''
# ----------------------------
# CALLCARE_LAST_MILE_RX_ENFORCER_V1
# Deterministic final-note medication enforcement:
# - Removes unsafe meds when renal disease and/or beta-lactam allergy flags present
# - Inserts fosfomycin-only suggestion (for physician review) when appropriate
# ----------------------------
import re as _re

def _sx_dict(state):
    sx = getattr(state, "symptoms", None) or {}
    return sx if isinstance(sx, dict) else {}

def _truthy(v) -> bool:
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return s in {"yes","y","true","1","present","positive"}

def _has_renal_flag(sx: dict) -> bool:
    # Structured flags used in dysuria pathways + free text med_exclusions
    if any(_truthy(sx.get(k)) for k in [
        "kidney_disease",
        "renal_disease",
        "reduced_kidney_function",
        "significantly_reduced_kidney_function",
        "ckd",
    ]):
        return True
    txt = str(sx.get("med_exclusions") or sx.get("med_exclusions_text") or "").lower()
    return bool(_re.search(r"\b(ckd|kidney|renal|dialysis|end[-\s]?stage|reduced kidney)\b", txt))

def _has_pcn_flag(sx: dict) -> bool:
    allergies = str(sx.get("allergies") or sx.get("allergies_text") or sx.get("med_allergies") or "").lower()
    return any(k in allergies for k in ["penicillin", "pcn", "amoxicillin", "augmentin", "beta-lactam"])

def _has_fosfomycin_allergy(sx: dict) -> bool:
    allergies = str(sx.get("allergies") or sx.get("allergies_text") or sx.get("med_allergies") or "").lower()
    return "fosfomycin" in allergies

def _rx_enforce_final_soap(soap_text: str, state) -> str:
    if not soap_text:
        return soap_text

    sx = _sx_dict(state)
    renal = _has_renal_flag(sx)
    pcn = _has_pcn_flag(sx)

    # If no key flags, leave note unchanged
    if not renal and not pcn:
        return soap_text

    # Remove unsafe lines anywhere in the note (covers LLM regimens + protocol injection)
    bad = []
    if renal:
        bad += ["nitrofurantoin", "macrobid", "tmp-smx", "trimethoprim", "sulfamethoxazole", "bactrim"]
    if pcn:
        bad += ["amoxicillin", "augmentin", "amox", "clavulanate", "cephalexin"]
        # Also remove generic cef* mentions (conservative)
        # We'll remove lines containing "cef" as a word-start token.
    bad_pat = _re.compile(r"|".join([_re.escape(x) for x in bad]), _re.I) if bad else None
    cef_pat = _re.compile(r"\bcef[a-z]+\b", _re.I)

    lines = soap_text.splitlines()
    kept = []
    removed_any = False
    for ln in lines:
        low = ln.lower()
        if bad_pat and bad_pat.search(ln):
            removed_any = True
            continue
        if pcn and cef_pat.search(ln):
            removed_any = True
            continue
        kept.append(ln)

    out = "\n".join(kept)

    # Insert a clear banner + fosfomycin-only option (for physician review) into Plan
    reason_parts = []
    if renal: reason_parts.append("renal disease / reduced kidney function")
    if pcn: reason_parts.append("beta-lactam allergy (penicillin/PCN)")
    reason = ", ".join(reason_parts)

    banner = f"Medication suggestions were filtered due to contraindication flags ({reason}). Physician review required."
    fos_line = "For physician review: consider fosfomycin 3 g PO once for uncomplicated cystitis if clinically appropriate."

    if _has_fosfomycin_allergy(sx):
        fos_line = "For physician review: no safe first-line suggestion identified based on allergy list; consider in-person evaluation or alternative per clinician judgment."

    # Insert under P: if present
    out_lines = out.splitlines()
    plan_idx = None
    for i, ln in enumerate(out_lines):
        if ln.strip() == "P:" or ln.strip().lower().startswith("plan"):
            plan_idx = i
            break

    if plan_idx is None:
        # append at end
        out = out.rstrip() + "\n\n" + banner + "\n" + fos_line + "\n"
        return out

    # avoid duplicates
    for j in range(plan_idx+1, min(plan_idx+60, len(out_lines))):
        if banner in out_lines[j] or fos_line in out_lines[j]:
            return out

    indent = _re.match(r"^(\s*)", out_lines[plan_idx]).group(1) if out_lines[plan_idx] else ""
    child = indent + "  "
    out_lines.insert(plan_idx+1, child + banner)
    out_lines.insert(plan_idx+2, child + fos_line)
    return "\n".join(out_lines)
'''.lstrip("\n")

    # Insert helper near the end, before NoteDraft is returned (safe place: before the final NoteDraft return)
    m = re.search(r"^\s*return\s+NoteDraft\(", t, flags=re.M)
    if not m:
        raise SystemExit("Could not find return NoteDraft( in note_builder.py to anchor insertion.")

    insert_at = m.start()
    t2 = t[:insert_at] + helper + "\n" + t[insert_at:]

    # Now apply enforcement right before NoteDraft is built.
    # We look for a line assigning soap_text into NoteDraft(soap=soap_text, ...)
    # Insert: soap_text = _rx_enforce_final_soap(soap_text, state)
    if "_rx_enforce_final_soap(soap_text, state)" not in t2:
        # Anchor on a nearby variable just before NoteDraft return; commonly soap_text is finalized above.
        # We'll insert immediately before 'return NoteDraft('
        t2 = t2[:insert_at] + "    soap_text = _rx_enforce_final_soap(soap_text, state)\n\n" + t2[insert_at:]

    P.write_text(t2, encoding="utf-8")
    print("Patched note_builder.py: last-mile Rx enforcer installed.")

if __name__ == "__main__":
    main()
