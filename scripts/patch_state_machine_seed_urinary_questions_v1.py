from pathlib import Path
import shutil, time, re

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("Missing app/clinical/state_machine.py")

    txt = P.read_text(encoding="utf-8")

    if "CALLCARE_SEED_DOMAIN_QUESTIONS_V1" in txt:
        print("Already patched. No changes.")
        return

    # Insert helper right after INTAKE_ORDER (or near top)
    marker = "INTAKE_ORDER = ["
    pos = txt.find(marker)
    if pos == -1:
        raise SystemExit("Could not find INTAKE_ORDER")

    insert_after = txt.find("]", pos)
    if insert_after == -1:
        raise SystemExit("Could not find end of INTAKE_ORDER list")
    insert_after += 1

    helper = """

# --- CALLCARE_SEED_DOMAIN_QUESTIONS_V1 ---
def _seed_domain_questions(state: CallState) -> None:
    \"\"\"Deterministically seed complaint-specific questions into _rag_questions.

    This is NOT per-condition YAML routing. It's a small set of domain modules.
    \"\"\"
    chief = (getattr(state, "chief_complaint", "") or "").strip().lower()
    sx = getattr(state, "symptoms", None) or {}
    if not isinstance(sx, dict):
        return

    # Default empty
    sx["_rag_questions"] = []
    sx["_rag_q_idx"] = 0

    # Urinary symptom domain
    urinary_kw = ["burn", "burning", "pee", "peeing", "urinate", "urinating", "dysuria", "uti", "cystitis", "bladder"]
    if any(k in chief for k in urinary_kw):
        sx["_rag_domain"] = "urinary_symptoms"
        sx["_rag_questions"] = [
            "How long have you had urinary symptoms? (e.g., 2 days, 1 week)",
            "Do you have a fever? (yes/no)",
            "Any back/flank pain near the kidneys? (yes/no)",
            "Any nausea or vomiting? (yes/no)",
            "Any vaginal discharge or pelvic pain? (yes/no)",
            "Are you needing to urinate more often or urgently than usual? (yes/no)",
            "Any blood in the urine? (yes/no/not sure)",
            "Have you had UTIs before? (yes/no)",
            "Have you taken any antibiotics or urinary pain medicine (like AZO/phenazopyridine) for this yet? (yes/no)",
        ]
    else:
        sx["_rag_domain"] = "general"
        sx["_rag_questions"] = [
            "When did this start?",
            "How severe is it right now (mild/moderate/severe)?",
            "Tell me the main symptoms you're having.",
            "Any fever? (yes/no)",
            "Any severe shortness of breath, chest pain/pressure, fainting, new one-sided weakness, or uncontrolled bleeding? (yes/no)",
        ]

    state.symptoms = sx
# --- END CALLCARE_SEED_DOMAIN_QUESTIONS_V1 ---
"""

    txt2 = txt[:insert_after] + helper + txt[insert_after:]

    # Now wire it: in process_answer, CHIEF stage, after setting chief and before moving on
    # Find: if state.stage == "CHIEF":
    lines = txt2.splitlines()
    out = []
    inserted = False
    for i, ln in enumerate(lines):
        out.append(ln)
        if ln.strip() == 'if state.stage == "CHIEF":':
            # next lines include: state.chief_complaint = t ; state.stage = "AGE"
            # We'll insert after chief assignment line.
            pass

    txt3 = "\n".join(out)

    # Simple regex-based insertion right after the chief assignment line in CHIEF stage
    pat = r'(if state\.stage == "CHIEF":\n\s+state\.chief_complaint\s*=\s*t\s*\n)'
    repl = r'\\1    _seed_domain_questions(state)\n'
    txt4, n = re.subn(pat, repl, txt2, count=1, flags=re.M)
    if n != 1:
        raise SystemExit("Could not wire _seed_domain_questions() into CHIEF stage (pattern not found).")

    backup()
    P.write_text(txt4 + ("\n" if not txt4.endswith("\n") else ""), encoding="utf-8")
    print("Patched state_machine.py: seeds domain questions (urinary symptoms) into RAG_QUESTIONS.")

if __name__ == "__main__":
    main()
