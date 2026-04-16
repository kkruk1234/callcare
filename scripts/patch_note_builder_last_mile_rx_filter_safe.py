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

    if "CALLCARE_LAST_MILE_RX_FILTER_SAFE_V1" in t:
        print("Already patched. No changes.")
        return

    helper = r'''
# ----------------------------
# CALLCARE_LAST_MILE_RX_FILTER_SAFE_V1
# Deterministic final-note medication filter (does NOT alter protocols; only cleans final SOAP text).
# Goal: prevent unsafe meds from appearing when renal disease and/or beta-lactam allergy is present.
# Also allows fosfomycin-only suggestion for clinician review in uncomplicated cystitis contexts.
# ----------------------------
import re as _re

def _cc_truthy(v) -> bool:
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return s in {"yes","y","true","1","present","positive"}

def _cc_sx(state):
    sx = getattr(state, "symptoms", None) or {}
    return sx if isinstance(sx, dict) else {}

def _cc_has_renal(sx: dict) -> bool:
    if any(_cc_truthy(sx.get(k)) for k in [
        "kidney_disease",
        "renal_disease",
        "reduced_kidney_function",
        "significantly_reduced_kidney_function",
        "ckd",
    ]):
        return True
    txt = str(sx.get("med_exclusions") or sx.get("med_exclusions_text") or "").lower()
    return bool(_re.search(r"\b(ckd|kidney|renal|dialysis|end[-\s]?stage|reduced kidney)\b", txt))

def _cc_has_pcn(sx: dict) -> bool:
    allergies = str(sx.get("allergies") or sx.get("allergies_text") or sx.get("med_allergies") or "").lower()
    return any(k in allergies for k in ["penicillin", "pcn", "amoxicillin", "augmentin", "beta-lactam"])

def _cc_has_fos_allergy(sx: dict) -> bool:
    allergies = str(sx.get("allergies") or sx.get("allergies_text") or sx.get("med_allergies") or "").lower()
    return "fosfomycin" in allergies

def _callcare_last_mile_rx_filter(soap_text: str, state) -> str:
    if not soap_text:
        return soap_text

    sx = _cc_sx(state)
    renal = _cc_has_renal(sx)
    pcn = _cc_has_pcn(sx)

    # If no flags, do nothing
    if not renal and not pcn:
        return soap_text

    # Remove unsafe med mentions anywhere (covers protocol injection + LLM prose)
    bad_terms = []
    if renal:
        # conservative: avoid nitrofurantoin + TMP-SMX when renal impairment is present/unknown
        bad_terms += ["nitrofurantoin", "macrobid", "tmp-smx", "trimethoprim", "sulfamethoxazole", "bactrim"]
    if pcn:
        # conservative: remove beta-lactams + cef* lines
        bad_terms += ["amoxicillin", "augmentin", "amox", "clavulanate", "cephalexin", "penicillin"]

    bad_pat = _re.compile(r"|".join([_re.escape(x) for x in bad_terms]), _re.I) if bad_terms else None
    cef_pat = _re.compile(r"\bcef[a-z]+\b", _re.I)

    lines = soap_text.splitlines()
    kept = []
    for ln in lines:
        if bad_pat and bad_pat.search(ln):
            continue
        if pcn and cef_pat.search(ln):
            continue
        kept.append(ln)

    out = "\n".join(kept)

    # Insert Plan banner + fosfomycin-only suggestion for physician review (unless fos allergy)
    reason_parts = []
    if renal: reason_parts.append("renal disease / reduced kidney function")
    if pcn: reason_parts.append("beta-lactam allergy (penicillin/PCN)")
    reason = ", ".join(reason_parts)

    banner = f"Medication suggestions filtered due to contraindication flags ({reason}). Physician review required."
    fos = "For physician review: consider fosfomycin 3 g PO once for uncomplicated cystitis if clinically appropriate."
    if _cc_has_fos_allergy(sx):
        fos = "For physician review: fosfomycin avoided due to listed allergy; consider alternative per clinician judgment or in-person evaluation."

    out_lines = out.splitlines()
    plan_idx = None
    for i, ln in enumerate(out_lines):
        if ln.strip() == "P:" or ln.strip().lower().startswith("plan"):
            plan_idx = i
            break

    if plan_idx is None:
        return out.rstrip() + "\n\n" + banner + "\n" + fos + "\n"

    # Avoid duplicates
    for j in range(plan_idx + 1, min(plan_idx + 60, len(out_lines))):
        if banner in out_lines[j] or fos in out_lines[j]:
            return out

    indent = _re.match(r"^(\s*)", out_lines[plan_idx]).group(1) if out_lines[plan_idx] else ""
    child = indent + "  "
    out_lines.insert(plan_idx + 1, child + banner)
    out_lines.insert(plan_idx + 2, child + fos)
    return "\n".join(out_lines)
'''.lstrip("\n")

    # Insert helper after the first blank line (after imports/docstring)
    m = re.search(r"\n\n", t)
    insert_at = m.end() if m else 0
    t2 = t[:insert_at] + helper + "\n" + t[insert_at:]

    # Now insert enforcement line immediately before the *final* "return NoteDraft(" (inside the same function).
    lines = t2.splitlines(True)
    idxs = [i for i,ln in enumerate(lines) if re.match(r"^\s*return\s+NoteDraft\(", ln)]
    if not idxs:
        raise SystemExit("Could not find 'return NoteDraft(' in note_builder.py")

    i = idxs[-1]
    indent = re.match(r"^(\s*)", lines[i]).group(1)
    inject_line = indent + "soap_text = _callcare_last_mile_rx_filter(soap_text, state)\n"

    # Only insert once
    window = "".join(lines[max(0,i-10):i+1])
    if "_callcare_last_mile_rx_filter(soap_text, state)" not in window:
        lines.insert(i, inject_line)

    P.write_text("".join(lines), encoding="utf-8")
    print("Patched note_builder.py safely: last-mile Rx filter added (won't break NoteDraft).")

if __name__ == "__main__":
    main()
