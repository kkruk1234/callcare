from pathlib import Path
import re, shutil, time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/finalize.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def ensure_imports(s: str) -> str:
    # Ensure NoteDraft is imported
    s = re.sub(
        r"from app\.core\.models import ([^\n]+)",
        lambda m: _add_to_models_import(m.group(0), "NoteDraft"),
        s,
        count=1,
    )

    # Ensure note_builder import includes now_iso + build_note_with_reason
    if re.search(r"from app\.clinical\.note_builder import", s):
        s = re.sub(
            r"from app\.clinical\.note_builder import[^\n]+",
            "from app.clinical.note_builder import now_iso, build_note_with_reason",
            s,
            count=1,
        )
    else:
        # Add it after other clinical imports if possible
        if "from app.clinical.review_queue import enqueue_review_packet" in s:
            s = s.replace(
                "from app.clinical.review_queue import enqueue_review_packet\n",
                "from app.clinical.review_queue import enqueue_review_packet\n"
                "from app.clinical.note_builder import now_iso, build_note_with_reason\n"
            )
        else:
            # Fallback: stick it near top
            s = "from app.clinical.note_builder import now_iso, build_note_with_reason\n" + s

    return s

def _add_to_models_import(line: str, name: str) -> str:
    m = re.match(r"from app\.core\.models import (.*)", line)
    if not m:
        return line
    parts = [p.strip() for p in m.group(1).split(",") if p.strip()]
    if name not in parts:
        parts.append(name)
    # de-dupe
    out = []
    for p in parts:
        if p not in out:
            out.append(p)
    return "from app.core.models import " + ", ".join(out)

def ensure_helper(s: str) -> str:
    if "CALLCARE_FINALIZE_NOTE_FALLBACK_V2" in s:
        return s

    helper = r'''
# --- CALLCARE_FINALIZE_NOTE_FALLBACK_V2 ---
def _fallback_note_draft(state: "CallState", reason: str, evidence) -> "NoteDraft":
    """
    Deterministic fail-closed note. Uses ONLY structured answers in state.
    Prevents ReviewPacket validation failures when LLM note generation fails.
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

    allergies = sx.get("allergies") or sx.get("med_allergies") or sx.get("medication_allergies") or getattr(state, "allergies", None)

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

    if allergies:
        s_lines.append(f"Medication allergies reported: {str(allergies).strip()}.")

    if preg:
        s_lines.append(f"Pregnancy status: {str(preg).strip()}.")

    if ans:
        s_lines.append("Structured history captured:")
        for k in sorted(ans.keys()):
            s_lines.append(f"- {k}: {ans.get(k)}")

    soap = []
    soap.append("S: " + (" ".join(s_lines).strip() if s_lines else "History captured; see structured answers."))
    soap.append("O: Phone-only encounter; no vitals or physical exam available.")
    soap.append("A: Automated assessment unavailable (note generation failed).")
    soap.append("P: Proceed with asynchronous physician review; consider in-person evaluation/testing as clinically appropriate.")
    if reason:
        soap.append(f"\n(NOTE: Automated note generation failed: {reason})")

    return NoteDraft(
        soap="\n".join(soap).strip() + "\n",
        patient_instructions=[],
        clinician_questions=[],
        risk_flags=[],
        evidence=evidence or [],
    )
# --- END CALLCARE_FINALIZE_NOTE_FALLBACK_V2 ---

'''.lstrip("\n")

    # Insert helper right before the first function definition in file
    mdef = re.search(r"^def\s+", s, flags=re.M)
    if not mdef:
        raise SystemExit("Could not find function definitions in finalize.py")
    return s[:mdef.start()] + helper + s[mdef.start():]

def patch_finalize_body(s: str) -> str:
    # Ensure inside finalize() we have _note_reason default
    # and inject fallback before ReviewPacket creation.

    # Find finalize() def block start
    m = re.search(r"^def\s+finalize\([^\n]*\):", s, flags=re.M)
    if not m:
        raise SystemExit("Could not locate def finalize(...) in finalize.py")

    # Insert _note_reason = "" after finalize signature line (first line after def)
    # We'll add only if not already present
    lines = s.splitlines()
    # Find line index of finalize def
    def_line_idx = None
    for i, ln in enumerate(lines):
        if re.match(r"^def\s+finalize\(", ln):
            def_line_idx = i
            break
    if def_line_idx is None:
        raise SystemExit("Could not locate finalize() line index")

    # Find first indented code line after def (skip decorators/blank lines)
    insert_idx = def_line_idx + 1
    while insert_idx < len(lines) and lines[insert_idx].strip() == "":
        insert_idx += 1

    # Determine indent used inside finalize()
    indent = "    "
    if insert_idx < len(lines):
        msp = re.match(r"^(\s+)", lines[insert_idx])
        if msp:
            indent = msp.group(1)

    already = any("_note_reason" in ln for ln in lines[def_line_idx:def_line_idx+40])
    if not already:
        lines.insert(insert_idx, indent + "_note_reason = ''  # CALLCARE_FINALIZE_NOTE_FALLBACK_V2")

    s2 = "\n".join(lines) + "\n"

    # Try to upgrade note generation call if it exists:
    # note = build_note(state)  -> note, _note_reason = build_note_with_reason(state)
    s2 = re.sub(
        r"(?m)^(\s*)note\s*=\s*build_note\(([^)]*)\)\s*$",
        r"\1note, _note_reason = build_note_with_reason(\2)",
        s2,
        count=1,
    )

    # Also handle patterns like: note = build_note(state=state)
    s2 = re.sub(
        r"(?m)^(\s*)note\s*=\s*build_note\(([^)]*)\)\s*$",
        r"\1note, _note_reason = build_note_with_reason(\2)",
        s2,
        count=1,
    )

    # Now inject fallback immediately BEFORE the first ReviewPacket( occurrence
    mp = re.search(r"(?m)^(\s*).*ReviewPacket\(", s2)
    if not mp:
        raise SystemExit("Could not locate ReviewPacket(...) construction in finalize.py")

    # Insert just before that line
    insert_pos = mp.start()

    injection = (
        f"{indent}# --- CALLCARE_FINALIZE_NOTE_FALLBACK_V2 ---\n"
        f"{indent}if note is None:\n"
        f"{indent}    note = _fallback_note_draft(state, _note_reason or 'note was None', evidence)\n"
        f"{indent}# --- END CALLCARE_FINALIZE_NOTE_FALLBACK_V2 ---\n\n"
    )

    s2 = s2[:insert_pos] + injection + s2[insert_pos:]
    return s2

def main():
    if not P.exists():
        raise SystemExit("Missing app/clinical/finalize.py")

    s = P.read_text(encoding="utf-8")
    s = ensure_imports(s)
    s = ensure_helper(s)
    s = patch_finalize_body(s)

    P.write_text(s, encoding="utf-8")
    print("Patched finalize.py: deterministic fallback NoteDraft injected before ReviewPacket creation.")

if __name__ == "__main__":
    backup()
    main()
