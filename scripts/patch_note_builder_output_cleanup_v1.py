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

    if "CALLCARE_OUTPUT_CLEANUP_V1" in t:
        print("Already patched. No changes.")
        return

    helper = r'''
# ----------------------------
# CALLCARE_OUTPUT_CLEANUP_V1
# Deterministic final-output cleanup:
# - Remove age-band phrasing in S
# - Convert bullet S to narrative
# - Ensure Differential present for common dysuria/UTI presentations
# - Remove "for physician review" phrasing
# - Remove NSAID suggestions if renal disease flagged
# - Hide clinician questions by default (async review is implicit)
# ----------------------------
import os as _os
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

def _cc_cleanup_physician_review_phrases(s: str) -> str:
    if not s:
        return s
    # Remove phrases the user doesn't want
    s = s.replace("Physician review required.", "")
    s = s.replace("physician review required.", "")
    s = s.replace("For physician review:", "Suggested option:")
    s = s.replace("for physician review", "")
    s = s.replace("pending clinician review", "pending clinician sign-off")
    return s

def _cc_remove_age_band_lines_in_S(lines: list[str]) -> list[str]:
    out = []
    for ln in lines:
        # kill lines like "- Patient is a female aged 18-64 years."
        if _re.search(r"\baged\s+\d", ln, flags=_re.I) and _re.search(r"\byears?\b", ln, flags=_re.I):
            continue
        if _re.search(r"\bage\s*band\b", ln, flags=_re.I):
            continue
        out.append(ln)
    return out

def _cc_debullet_subjective(soap_text: str) -> str:
    if not soap_text:
        return soap_text
    lines = soap_text.splitlines()
    # find S: header
    s_idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == "S:" or ln.strip().startswith("S:"):
            s_idx = i
            break
    if s_idx is None:
        return soap_text

    # find end of S: at next O:/A:/P:
    end = len(lines)
    for j in range(s_idx + 1, len(lines)):
        if _re.match(r"^\s*(O|A|P)\s*:\s*$", lines[j].strip()):
            end = j
            break

    s_block = lines[s_idx+1:end]
    s_block = _cc_remove_age_band_lines_in_S(s_block)

    bullets = []
    nonbul = []
    for ln in s_block:
        if ln.strip().startswith("-"):
            bullets.append(_re.sub(r"^\s*-\s*", "", ln).strip())
        else:
            nonbul.append(ln)

    if not bullets:
        return "\n".join(lines)

    # Convert bullets to a narrative paragraph.
    # Keep any existing non-bullet lines first.
    narrative_parts = [b.rstrip(".") for b in bullets if b]
    narrative = " ".join([p + "." for p in narrative_parts]).replace("..", ".").strip()

    new_s = []
    for ln in nonbul:
        if ln.strip():
            new_s.append(ln)
    if narrative:
        new_s.append(narrative)

    new_lines = lines[:s_idx+1] + [" " + x if x and not x.startswith(" ") else x for x in new_s] + lines[end:]
    return "\n".join(new_lines)

def _cc_ensure_differential(soap_text: str, state) -> str:
    """
    If Assessment lacks a Differential section, add a short differential for common dysuria/UTI complaints.
    Conservative and clinician-grade (no dosing).
    """
    if not soap_text:
        return soap_text

    sx = _cc_sx(state)
    chief = str(getattr(state, "chief_complaint", "") or "").lower()
    pathway_id = str((sx.get("_pathway") or {}).get("id") or "")

    likely_dysuria = ("burn" in chief and ("pee" in chief or "urin" in chief)) or ("dysuria" in chief) or (pathway_id in {"dysuria_uti","urinary_frequency_no_pain"})
    if not likely_dysuria:
        return soap_text

    # already has differential?
    if _re.search(r"\bDifferential\b", soap_text, flags=_re.I):
        return soap_text

    lines = soap_text.splitlines()

    # locate A:
    a_idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == "A:" or ln.strip().startswith("A:"):
            a_idx = i
            break
    if a_idx is None:
        return soap_text

    # insert after first 1-3 assessment lines, before P: if possible
    insert_at = None
    for j in range(a_idx + 1, len(lines)):
        if _re.match(r"^\s*P\s*:\s*$", lines[j].strip()):
            insert_at = j
            break
    if insert_at is None:
        insert_at = min(len(lines), a_idx + 6)

    diff = "Differential: uncomplicated cystitis; pyelonephritis (if fever/flank pain develops); vaginitis/cervicitis or STI; urethritis; nephrolithiasis; interstitial cystitis; chemical/irritant cystitis."
    lines.insert(insert_at, diff)
    return "\n".join(lines)

def _cc_cleanup_plan_banner_terms(soap_text: str) -> str:
    return _cc_cleanup_physician_review_phrases(soap_text)

def _cc_cleanup_patient_instructions(instr: str, state) -> str:
    if not instr:
        return instr
    sx = _cc_sx(state)
    renal = _cc_has_renal(sx)
    out_lines = instr.splitlines()
    cleaned = []
    for ln in out_lines:
        # remove ibuprofen/NSAID suggestion lines if renal disease
        if renal and _re.search(r"\b(ibuprofen|advil|naproxen|aleve|nsaid)\b", ln, flags=_re.I):
            continue
        cleaned.append(ln)
    return _cc_cleanup_physician_review_phrases("\n".join(cleaned))

def _cc_hide_clinician_questions(default_list):
    # Async review is implicit; only include checklist if explicitly enabled.
    enabled = _os.getenv("CALLCARE_INCLUDE_REVIEWER_CHECKLIST", "0") == "1"
    return default_list if enabled else []
'''.lstrip("\n")

    # Insert helper once after initial imports/docstring (first double newline)
    m = re.search(r"\n\n", t)
    insert_at = m.end() if m else 0
    t2 = t[:insert_at] + helper + "\n" + t[insert_at:]

    # Now: inject the cleanup calls right before the final return NoteDraft(
    lines = t2.splitlines(True)
    idxs = [i for i,ln in enumerate(lines) if re.match(r"^\s*return\s+NoteDraft\(", ln)]
    if not idxs:
        raise SystemExit("Could not find final 'return NoteDraft(' in note_builder.py")
    i = idxs[-1]
    indent = re.match(r"^(\s*)", lines[i]).group(1)

    inject = [
        indent + "soap_text = _cc_debullet_subjective(soap_text)\n",
        indent + "soap_text = _cc_ensure_differential(soap_text, state)\n",
        indent + "soap_text = _cc_cleanup_plan_banner_terms(soap_text)\n",
        indent + "patient_instructions = _cc_cleanup_patient_instructions(patient_instructions, state)\n",
        indent + "clinician_questions = _cc_hide_clinician_questions(clinician_questions)\n",
    ]

    window = "".join(lines[max(0,i-30):i+1])
    if "CALLCARE_OUTPUT_CLEANUP_V1" not in window:
        lines.insert(i, "\n")  # spacer
        for ln in reversed(inject):
            lines.insert(i, ln)

    P.write_text("".join(lines), encoding="utf-8")
    print("Patched note_builder.py: output cleanup + clinician questions hidden by default.")
    
if __name__ == "__main__":
    main()
