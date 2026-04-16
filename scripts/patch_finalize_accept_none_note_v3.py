from pathlib import Path
import re, shutil, time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/finalize.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def main():
    s = P.read_text(encoding="utf-8")

    if "CALLCARE_FINALIZE_NOTE_FALLBACK_V3" in s:
        print("Already patched (V3). No changes.")
        return

    # 1) Ensure imports we need exist
    # - build_note_with_reason (from note_builder)
    # - as_evidence_refs (adapter) for rag evidence dicts -> EvidenceRef
    if "from app.clinical.note_builder import now_iso" in s and "build_note_with_reason" not in s:
        s = s.replace(
            "from app.clinical.note_builder import now_iso",
            "from app.clinical.note_builder import now_iso, build_note_with_reason",
            1,
        )
    elif "build_note_with_reason" not in s:
        # if the import line differs, add a new import near top
        s = s.replace(
            "from app.clinical.note_builder import now_iso\n",
            "from app.clinical.note_builder import now_iso, build_note_with_reason\n",
            1,
        )

    if "from app.clinical.evidence_adapter import as_evidence_refs" not in s:
        # insert after note_builder import (line 7 in your file)
        s = s.replace(
            "from app.clinical.note_builder import now_iso, build_note_with_reason\n",
            "from app.clinical.note_builder import now_iso, build_note_with_reason\n"
            "from app.clinical.evidence_adapter import as_evidence_refs\n",
            1,
        )

    # 2) Find finalize() definition line (it exists per your output)
    m = re.search(r"(?m)^def\s+finalize\s*\(\s*session_id\s*:\s*str\s*,\s*note\s*:\s*NoteDraft\s*,\s*state\s*:\s*Optional\[CallState\]\s*=\s*None\s*\)\s*->\s*ReviewPacket\s*:", s)
    if not m:
        raise SystemExit("Could not locate def finalize(session_id: str, note: NoteDraft, state: Optional[CallState] = None) -> ReviewPacket:")

    # Determine indentation inside finalize() (assume 4 spaces)
    # Insert block right after def line
    lines = s.splitlines()
    def_line_idx = None
    for i, ln in enumerate(lines):
        if re.match(r"^def\s+finalize\s*\(", ln):
            def_line_idx = i
            break
    if def_line_idx is None:
        raise SystemExit("Could not locate finalize() line index")

    insert_idx = def_line_idx + 1
    # skip blank lines
    while insert_idx < len(lines) and lines[insert_idx].strip() == "":
        insert_idx += 1

    # detect indent from first code line
    indent = "    "
    if insert_idx < len(lines):
        ms = re.match(r"^(\s+)", lines[insert_idx])
        if ms:
            indent = ms.group(1)

    inject = [
        f"{indent}# --- CALLCARE_FINALIZE_NOTE_FALLBACK_V3 ---",
        f"{indent}_note_reason = ''",
        f"{indent}# Accept legacy callers passing (NoteDraft, reason) or None",
        f"{indent}if isinstance(note, tuple):",
        f"{indent}    try:",
        f"{indent}        _note_reason = '' if len(note) < 2 else str(note[1] or '')",
        f"{indent}        note = note[0] if len(note) >= 1 else None",
        f"{indent}    except Exception:",
        f"{indent}        note = None",
        f"{indent}# If note is None, try building it here (preferred) using state",
        f"{indent}if note is None and state is not None:",
        f"{indent}    try:",
        f"{indent}        note, _note_reason = build_note_with_reason(state)",
        f"{indent}    except Exception as _e:",
        f"{indent}        _note_reason = str(_e)",
        f"{indent}        note = None",
        f"{indent}# Deterministic fallback NoteDraft (never invent symptoms/negatives)",
        f"{indent}if note is None:",
        f"{indent}    sx = getattr(state, 'symptoms', None) or {{}}",
        f"{indent}    if not isinstance(sx, dict):",
        f"{indent}        sx = {{}}",
        f"{indent}    ans = sx.get('_answers') or {{}}",
        f"{indent}    if not isinstance(ans, dict):",
        f"{indent}        ans = {{}}",
        f"{indent}    chief = (getattr(state, 'chief_complaint', '') or '').strip() if state is not None else ''",
        f"{indent}    allergies = sx.get('allergies') or sx.get('med_allergies') or sx.get('medication_allergies') or getattr(state, 'allergies', None) if state is not None else None",
        f"{indent}    preg = ans.get('pregnancy') or sx.get('pregnancy_possible') or getattr(state, 'pregnancy_possible', None) if state is not None else None",
        f"{indent}    s_lines = []",
        f"{indent}    if chief:",
        f"{indent}        s_lines.append(f\"Patient presents with: {{chief}}.\")",
        f"{indent}    else:",
        f"{indent}        s_lines.append(\"Patient presents with a medical concern (chief complaint not recorded).\")",
        f"{indent}    if allergies:",
        f"{indent}        s_lines.append(f\"Medication allergies reported: {{str(allergies).strip()}}.\")",
        f"{indent}    if preg:",
        f"{indent}        s_lines.append(f\"Pregnancy status: {{str(preg).strip()}}.\")",
        f"{indent}    if ans:",
        f"{indent}        s_lines.append(\"Structured history captured:\")",
        f"{indent}        for k in sorted(ans.keys()):",
        f"{indent}            s_lines.append(f\"- {{k}}: {{ans.get(k)}}\")",
        f"{indent}    soap = []",
        f"{indent}    soap.append(\"S: \" + \" \".join(s_lines).strip())",
        f"{indent}    soap.append(\"O: Phone-only encounter; no vitals or physical exam available.\")",
        f"{indent}    soap.append(\"A: Automated assessment unavailable (note generation failed).\")",
        f"{indent}    soap.append(\"P: Proceed with asynchronous physician review; consider in-person evaluation/testing as clinically appropriate.\")",
        f"{indent}    if _note_reason:",
        f"{indent}        soap.append(f\"\\n(NOTE: Automated note generation failed: {{_note_reason}})\")",
        f"{indent}    note = NoteDraft(soap=\"\\n\".join(soap).strip() + \"\\n\", patient_instructions=[], clinician_questions=[], risk_flags=[], evidence=[])",
        f"{indent}# If RAG evidence exists in state, attach it deterministically (do not rely on manifests)",
        f"{indent}try:",
        f"{indent}    if state is not None:",
        f"{indent}        sx = getattr(state, 'symptoms', None) or {{}}",
        f"{indent}        if isinstance(sx, dict):",
        f"{indent}            rag = sx.get('_rag') or {{}}",
        f"{indent}            ev = rag.get('evidence') if isinstance(rag, dict) else None",
        f"{indent}            if isinstance(ev, list) and ev and (not getattr(note, 'evidence', None)):",
        f"{indent}                # ensure keys",
        f"{indent}                for i, d in enumerate(ev, start=1):",
        f"{indent}                    if isinstance(d, dict) and not d.get('key'):",
        f"{indent}                        d['key'] = f\"EVID_{{i}}\"",
        f"{indent}                note.evidence = as_evidence_refs(ev)  # type: ignore",
        f"{indent}except Exception:",
        f"{indent}    pass",
        f"{indent}# --- END CALLCARE_FINALIZE_NOTE_FALLBACK_V3 ---",
        "",
    ]

    lines[insert_idx:insert_idx] = inject
    P.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Patched finalize.py: finalize() now tolerates None/tuple note and always outputs a valid NoteDraft.")

if __name__ == "__main__":
    backup()
    main()
