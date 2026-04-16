from pathlib import Path
import re, shutil, time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/finalize.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("Missing app/clinical/finalize.py")

    s = P.read_text(encoding="utf-8")

    if "CALLCARE_FINALIZE_NOTE_FALLBACK_V1" in s:
        print("Already patched. No changes.")
        return

    # 1) Ensure we import NoteDraft and build_note_with_reason
    # Add/adjust note_builder import
    if "from app.clinical.note_builder import" in s:
        s = re.sub(
            r"from app\.clinical\.note_builder import ([^\n]+)",
            lambda m: _fix_note_builder_import(m.group(0)),
            s,
            count=1,
        )
    else:
        # Insert a new import near top after other app.clinical imports
        s = s.replace(
            "from app.clinical.review_queue import enqueue_review_packet\n",
            "from app.clinical.review_queue import enqueue_review_packet\n"
            "from app.clinical.note_builder import build_note_with_reason, now_iso\n",
        )

    # Ensure NoteDraft is imported from app.core.models
    if "NoteDraft" not in s:
        s = re.sub(
            r"from app\.core\.models import ([^\n]+)",
            lambda m: _add_note_draft_to_models_import(m.group(0)),
            s,
            count=1,
        )

    # 2) Inject fallback helper near top-level (after imports)
    insert_marker = "\n\n"
    insert_at = s.find(insert_marker)
    if insert_at == -1:
        raise SystemExit("Could not find insertion point in finalize.py")
    # Place helper after the first blank line after imports (safe)
    # We'll insert after the last import block by finding first "def " occurrence
    mdef = re.search(r"^def\s+", s, flags=re.M)
    if not mdef:
        raise SystemExit("Could not find any function definitions in finalize.py to anchor insertion.")
    helper_pos = mdef.start()

    helper = r'''
# --- CALLCARE_FINALIZE_NOTE_FALLBACK_V1 ---
def _fallback_note_draft(state: "CallState", reason: str, evidence) -> "NoteDraft":
    """
    Deterministic fail-closed note. Uses ONLY structured answers already in state.
    Never invents symptoms/negatives. This prevents ReviewPacket validation failures.
    """
    sx = getattr(state, "symptoms", None) or {}
    if not isinstance(sx, dict):
        sx = {}
    ans = sx.get("_answers") or {}
    if not isinstance(ans, dict):
        ans = {}

    chief = (getattr(state, "chief_complaint", "") or "").strip()
    age = sx.get("age_years") or getattr(state, "age_years", None)
    sex = ans.get("sex_at_birth") or sx.get("sex_at_birth") or getattr(state, "sex_at_birth", None)
    preg = ans.get("pregnancy") or sx.get("pregnancy_possible") or getattr(state, "pregnancy_possible", None)
    allergies = sx.get("allergies") or sx.get("med_allergies") or getattr(state, "allergies", None)

    s_lines = []
    head = []
    if age:
        head.append(f"{age}-year-old")
    if sex:
        head.append(str(sex))
    if head:
        s_lines.append(" ".join(head) + f" presents with: {chief or 'chief complaint not recorded'}.")
    else:
        s_lines.append(f"Patient presents with: {chief or 'chief complaint not recorded'}.")

    # Only list what was actually answered
    if allergies:
        s_lines.append(f"Medication allergies reported: {str(allergies).strip()}.")
    if preg:
        s_lines.append(f"Pregnancy status: {str(preg).strip()}.")

    # Structured answers dump (only keys that exist)
    if ans:
        s_lines.append("Structured history captured:")
        for k in sorted(ans.keys()):
            s_lines.append(f"- {k}: {ans.get(k)}")

    soap = []
    soap.append("S: " + (" ".join(s_lines).strip() if s_lines else "History captured; see structured answers."))
    soap.append("O: Phone-only encounter; no vitals or physical exam available.")
    soap.append("A: Unable to generate full assessment automatically (note generation unavailable).")
    soap.append("P: Physician review required; consider in-person evaluation/testing as clinically appropriate.")
    if reason:
        soap.append(f"\n(NOTE: Automated note generation failed: {reason})")

    return NoteDraft(
        soap="\n".join(soap).strip() + "\n",
        patient_instructions=[],
        clinician_questions=[],
        risk_flags=[],
        evidence=evidence or [],
    )
# --- END CALLCARE_FINALIZE_NOTE_FALLBACK_V1 ---

'''.lstrip("\n")

    s = s[:helper_pos] + helper + s[helper_pos:]

    # 3) Replace build_note(...) usage with build_note_with_reason + fallback
    # Common patterns:
    #   note = build_note(state)
    #   if not note: ...
    # We'll robustly swap the first occurrence of "build_note(" inside finalize().
    if "build_note_with_reason" not in s:
        raise SystemExit("Failed to insert build_note_with_reason import.")

    # In finalize(), replace a line that assigns note with build_note(...) if present
    s2 = re.sub(
        r"(?m)^\s*note\s*=\s*build_note\((.*?)\)\s*$",
        r"    note, _note_reason = build_note_with_reason(\1)",
        s,
        count=1,
    )

    # If we didn't find that exact line, try a looser replacement inside finalize()
    if s2 == s:
        s2 = re.sub(
            r"build_note\((state|session_id|.*?\))",
            r"build_note_with_reason(\1",
            s,
            count=1,
        )
        s = s2
    else:
        s = s2

    # Ensure fallback is applied before ReviewPacket creation by injecting:
    # if note is None: note = _fallback_note_draft(...)
    # We'll insert this immediately after we set note,_note_reason (if that line exists).
    if "note, _note_reason = build_note_with_reason" in s:
        s = re.sub(
            r"(?m)^(\s*note,\s*_note_reason\s*=\s*build_note_with_reason\([^\n]+\)\s*)$",
            r"\1\n    if note is None:\n        note = _fallback_note_draft(state, _note_reason, evidence)\n",
            s,
            count=1,
        )
    else:
        # If we didn't match, bail (better to be explicit than half-patch)
        raise SystemExit("Could not locate note assignment line to inject fallback.")

    P.write_text(s, encoding="utf-8")
    print("Patched finalize.py: fallback NoteDraft prevents ReviewPacket validation crash.")

def _fix_note_builder_import(line: str) -> str:
    # Normalize note_builder imports to include build_note_with_reason and now_iso
    # Example input: from app.clinical.note_builder import now_iso
    if "build_note_with_reason" in line and "now_iso" in line:
        return line
    # Remove existing import list and replace cleanly
    return "from app.clinical.note_builder import build_note_with_reason, now_iso"

def _add_note_draft_to_models_import(line: str) -> str:
    # line like: from app.core.models import EvidenceRef, CallState, ReviewPacket
    if "NoteDraft" in line:
        return line
    m = re.match(r"from app\.core\.models import (.*)", line)
    if not m:
        return line
    parts = [p.strip() for p in m.group(1).split(",") if p.strip()]
    parts.append("NoteDraft")
    # de-dupe
    seen = []
    for p in parts:
        if p not in seen:
            seen.append(p)
    return "from app.core.models import " + ", ".join(seen)

if __name__ == "__main__":
    backup()
    main()
