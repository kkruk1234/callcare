from pathlib import Path
import re, shutil, time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/note_builder.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("Missing app/clinical/note_builder.py")

    s = P.read_text(encoding="utf-8")

    # 1) Ensure we import os (for env flags)
    if "import os" not in s:
        # insert after __future__ import line
        s = s.replace("from __future__ import annotations\n\n", "from __future__ import annotations\n\nimport os\n\n", 1)

    # 2) Replace _is_rag_active with env-aware version
    pat_is = re.compile(r"^def _is_rag_active\(state: CallState\) -> bool:.*?\n(?=^def |\Z)", re.M | re.S)
    m = pat_is.search(s)
    if not m:
        raise SystemExit("Could not locate _is_rag_active() in note_builder.py")

    new_is = r'''
def _is_rag_active(state: CallState) -> bool:
    """
    Treat RAG as active if:
      - state.symptoms['_rag'] exists (orchestrator artifacts), OR
      - pathway_id is 'rag_intake', OR
      - CALLCARE_RAG_INTAKE_DEFAULT=1 and not CALLCARE_RAG_DISABLED=1
    """
    if os.getenv("CALLCARE_RAG_DISABLED", "0") == "1":
        return False

    sx = getattr(state, "symptoms", None) or {}
    if isinstance(sx, dict):
        rag = sx.get("_rag") or {}
        if isinstance(rag, dict) and (rag.get("plan") or rag.get("evidence") or rag.get("mode") == "rag"):
            return True
        pid = (sx.get("_pathway") or {}).get("id") if isinstance(sx.get("_pathway"), dict) else ""
        if str(pid or "") == "rag_intake":
            return True

    # Env default-on
    return os.getenv("CALLCARE_RAG_INTAKE_DEFAULT", "0") == "1"
'''.lstrip("\n")

    s = s[:m.start()] + new_is + s[m.end():]

    # 3) Replace note generation entrypoint section so build_note returns NoteDraft (not tuple)
    # We locate the "Note generation entrypoint" header and replace to EOF.
    anchor = "# Note generation entrypoint"
    idx = s.find(anchor)
    if idx == -1:
        raise SystemExit("Could not find '# Note generation entrypoint' section in note_builder.py")

    s = s[:idx] + r'''
# ----------------------------
# Note generation entrypoint
# ----------------------------

def build_note_with_reason(state: CallState) -> Tuple[Optional[NoteDraft], str]:
    """
    Internal helper returning (NoteDraft|None, error_reason).
    """
    evidence = _best_snippets(state, max_snips=8)
    prompt = _build_prompt(state, evidence)

    try:
        llm = importlib.import_module("app.clinical.llm_note_writer")
        generate_note_text = getattr(llm, "generate_note_text", None)
        if not callable(generate_note_text):
            return None, "llm_note_writer.generate_note_text not callable"

        txt = generate_note_text(prompt) or ""
        txt = str(txt)

        # NoteDraft schema in your repo expects list[str] for patient_instructions
        patient_instructions: List[str] = []
        clinician_questions: List[str] = []
        risk_flags: List[str] = []

        draft = NoteDraft(
            soap=txt.strip() + ("\n" if txt and not txt.endswith("\n") else ""),
            patient_instructions=patient_instructions,
            clinician_questions=clinician_questions,
            risk_flags=risk_flags,
            evidence=evidence,
        )
        return draft, ""
    except Exception as e:
        return None, str(e)

def build_note(state: CallState) -> Optional[NoteDraft]:
    """
    Public API used by finalize.py. MUST return NoteDraft (or None), not a tuple.
    """
    draft, _reason = build_note_with_reason(state)
    return draft
''' + "\n"

    P.write_text(s, encoding="utf-8")
    print("Patched note_builder.py: build_note() now returns NoteDraft; RAG evidence retrieval enabled via env flag.")

if __name__ == "__main__":
    backup()
    main()
