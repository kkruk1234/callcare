from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

def backup(p: Path) -> None:
    dst = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, dst)
    print(f"Backed up: {p} -> {dst}")

def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")

def write(p: Path, s: str) -> None:
    p.write_text(s, encoding="utf-8")

def ensure_imports(t: str) -> str:
    # Ensure `import os`
    if not re.search(r"^\s*import\s+os\s*$", t, flags=re.M):
        # Put near top after typing import line if present
        m = re.search(r"^(from\s+typing\s+import[^\n]*\n)", t, flags=re.M)
        if m:
            insert_at = m.end()
            t = t[:insert_at] + "import os\n" + t[insert_at:]
        else:
            t = "import os\n" + t

    # Ensure orchestrator imports (idempotent)
    if "rag_intake_orchestrator" not in t:
        add = (
            "from app.clinical.rag_intake_orchestrator import build_plan, OrchestratorConfig\n"
            "from app.clinical.llm_intake_planner import Demographics\n"
        )
        # Insert after existing app imports if possible
        m2 = re.search(r"^(from\s+app\.[^\n]+\n)+", t, flags=re.M)
        if m2:
            insert_at = m2.end()
            t = t[:insert_at] + add + t[insert_at:]
        else:
            # Insert after os import
            m3 = re.search(r"^\s*import\s+os\s*$", t, flags=re.M)
            if m3:
                insert_at = m3.end()
                t = t[:insert_at] + "\n" + add + t[insert_at:]
            else:
                t = add + t
    return t

def ensure_helpers(t: str) -> str:
    if "def _rag_intake_enabled" in t:
        return t

    helper_block = r'''
# ----------------------------
# RAG Intake (Generalist) Feature Flags + Helpers
# ----------------------------

def _rag_intake_enabled() -> bool:
    return (os.getenv("CALLCARE_RAG_INTAKE_DEFAULT", "0") == "1") and (os.getenv("CALLCARE_RAG_DISABLED", "0") != "1")


def _call_llm_for_planner(prompt: str) -> str:
    """
    Very small adapter so we don't guess your exact LLM module.
    Tries several common call sites. If none exist, raise and RAG plan will fallback safely.
    """
    # Hard disable
    if os.getenv("CALLCARE_LLM_DISABLED", "0") == "1":
        raise RuntimeError("CALLCARE_LLM_DISABLED=1")

    # Try common internal modules (non-fatal if missing)
    try:
        from app.clinical.llm import call_llm  # type: ignore
        return call_llm(prompt)
    except Exception:
        pass

    try:
        from app.clinical.llm_client import call_llm  # type: ignore
        return call_llm(prompt)
    except Exception:
        pass

    try:
        from app.clinical.llm_utils import call_llm  # type: ignore
        return call_llm(prompt)
    except Exception:
        pass

    # Last resort: see if note_writer exposes something usable
    try:
        from app.clinical.llm_note_writer import call_llm  # type: ignore
        return call_llm(prompt)
    except Exception:
        pass

    raise RuntimeError("No LLM call function found (planner cannot run).")


def _build_rag_demographics(state: CallState) -> Demographics:
    age = int(state.symptoms.get("age_years") or 0)
    preg = (state.symptoms.get("pregnancy_possible") or "unknown")
    allergies = (state.symptoms.get("allergies") or state.symptoms.get("allergies_text") or "")
    return Demographics(age_years=age, pregnancy_possible=str(preg), allergies_text=str(allergies))


def _rag_questions_from_state(state: CallState) -> list:
    rag = state.symptoms.get("_rag") or {}
    plan = rag.get("plan") or {}
    qs = plan.get("questions") or []
    out = []
    for q in qs:
        if not isinstance(q, dict):
            continue
        qtype = q.get("type")
        item = {
            "prompt": q.get("prompt", ""),
            "type": qtype,
            "store_as": q.get("store_as", ""),
        }
        # Your YAML loader supports 'options' (multiselect) – use that for multiple_choice too.
        if qtype == "multiple_choice":
            item["options"] = q.get("choices") or []
        out.append(item)
    return out
'''.lstrip("\n")

    # Insert helpers after the PATHWAYS_DIR block if present, else after imports.
    m = re.search(r"^PATHWAYS_DIR\s*=.*\n", t, flags=re.M)
    if m:
        insert_at = m.end()
        return t[:insert_at] + "\n\n" + helper_block + "\n" + t[insert_at:]
    else:
        # After imports
        m2 = re.search(r"(\n\n)", t)
        if m2:
            insert_at = m2.end()
            return t[:insert_at] + helper_block + "\n" + t[insert_at:]
        return helper_block + "\n" + t

def patch_allergies_stage(t: str) -> str:
    """
    After allergies are collected, build RAG plan once (if enabled).
    If it fails, do nothing and continue with pathway mode.
    """
    if "CALLCARE_RAG_INTAKE_DEFAULT" in t and "_rag" in t and "Planner failed" in t:
        # already patched (rough heuristic)
        return t

    # Find the ALLERGIES stage block start
    m = re.search(r'^\s*if\s+state\.stage\s*==\s*"ALLERGIES"\s*:\s*\n', t, flags=re.M)
    if not m:
        raise RuntimeError('Could not find: if state.stage == "ALLERGIES":')

    # We insert near the end of that block: right before the "return" that exits ALLERGIES stage.
    # We target the FIRST "return" after the ALLERGIES stage header that is indented at 8 spaces.
    start = m.end()
    after = t[start:]

    # Find a return aligned with 8 spaces within this block. This assumes your function uses 4-space indents.
    mret = re.search(r'^\s{8}return\s*\n', after, flags=re.M)
    if not mret:
        raise RuntimeError('Could not find a "return" inside ALLERGIES stage block to anchor insertion.')

    insert_at = start + mret.start()

    injection = r'''
        # --- RAG Intake Default Mode (build plan after age + allergies are known) ---
        if _rag_intake_enabled() and not state.symptoms.get("_rag_built"):
            try:
                demo = _build_rag_demographics(state)
                artifacts = build_plan(
                    chief=state.chief_complaint,
                    demographics=demo,
                    llm_call_fn=_call_llm_for_planner,
                    cfg=OrchestratorConfig(),
                )
                # Store minimal artifacts for downstream note + review packet
                state.symptoms["_rag"] = {
                    "mode": artifacts.plan_mode,
                    "validation_reason": artifacts.validation_reason,
                    "plan": artifacts.plan,
                    "evidence": [
                        {
                            "key": e.key,
                            "title": e.title,
                            "url": e.url,
                            "publisher": e.publisher,
                            "date": e.date,
                            "text": e.text,
                        }
                        for e in (artifacts.evidence or [])
                    ],
                }
                state.symptoms["_rag_built"] = True
            except Exception as _e:
                # Fail closed: keep normal pathway interview
                state.symptoms["_rag_built"] = True
                state.symptoms["_rag_error"] = str(_e)
        # --- End RAG Intake Default Mode ---
'''.lstrip("\n")

    return t[:insert_at] + injection + t[insert_at:]

def patch_next_prompt_pathway_q(t: str) -> str:
    """
    In next_prompt(), stage PATHWAY_Q: if _rag exists, use rag questions instead of YAML.
    """
    # Find the exact block shown in your output:
    # if state.stage == "PATHWAY_Q":
    #     pathway_id = ...
    #     questions = _load_questions_for(pathway_id)
    m = re.search(r'^\s*if\s+state\.stage\s*==\s*"PATHWAY_Q"\s*:\s*\n', t, flags=re.M)
    if not m:
        raise RuntimeError('Could not find: if state.stage == "PATHWAY_Q":')

    # Replace the first two assignment lines inside PATHWAY_Q with a conditional.
    # We target:
    #   pathway_id = ...
    #   questions = _load_questions_for(pathway_id)
    block_start = m.end()
    tail = t[block_start:]

    m2 = re.search(
        r'^\s{8}pathway_id\s*=\s*[^\n]*\n\s{8}questions\s*=\s*_load_questions_for\(\s*pathway_id\s*\)\s*\n',
        tail,
        flags=re.M
    )
    if not m2:
        # Maybe your formatting differs slightly; bail safely.
        raise RuntimeError('Could not find the PATHWAY_Q assignments (pathway_id + _load_questions_for) to patch safely.')

    repl = r'''        # RAG intake: if present, use plan questions; otherwise use pathway YAML questions
        if state.symptoms.get("_rag") and (state.symptoms.get("_rag") or {}).get("plan"):
            pathway_id = "rag_intake"
            questions = _rag_questions_from_state(state)
        else:
            pathway_id = (state.symptoms.get("_pathway") or {}).get("id") or "cough_uri"
            questions = _load_questions_for(pathway_id)
'''

    new_tail = tail[:m2.start()] + repl + tail[m2.end():]
    return t[:block_start] + new_tail

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/state_machine.py")

    backup(P)
    t = read(P)

    t = ensure_imports(t)
    t = ensure_helpers(t)
    t = patch_allergies_stage(t)
    t = patch_next_prompt_pathway_q(t)

    write(P, t)
    print("Patched app/clinical/state_machine.py")

if __name__ == "__main__":
    main()
