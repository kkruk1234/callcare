from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")

FILES = [
    Path("app/clinical/state_machine.py"),
    Path("app/clinical/decision_engine.py"),
]

def backup(p: Path) -> None:
    if p.exists():
        dst = p.with_suffix(p.suffix + f".bak_{TS}")
        shutil.copy2(p, dst)
        print(f"Backed up: {p} -> {dst}")

def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")

def write(p: Path, s: str) -> None:
    p.write_text(s, encoding="utf-8")

def try_patch_state_machine(text: str) -> tuple[bool, str, str]:
    """
    Goal: Add a RAG-intake branch AFTER universal gate but BEFORE pathway interview.

    We look for common anchor patterns.
    If found, insert:
      - import os
      - from app.clinical.rag_intake_orchestrator import build_plan, OrchestratorConfig
      - a conditional branch on env var CALLCARE_RAG_INTAKE_DEFAULT / CALLCARE_RAG_DISABLED
    """

    # If already patched, bail.
    if "CALLCARE_RAG_INTAKE_DEFAULT" in text and "rag_intake_orchestrator" in text:
        return (False, text, "state_machine.py already appears patched for RAG intake.")

    # Heuristic anchors (we DO NOT patch unless one matches cleanly)
    anchors = [
        r"(def\s+run_call\(|def\s+run_session\(|def\s+run\()",            # common runner
        r"(STATE_CHIEF|CHIEF_COMPLAINT|collect_chief|ask_chief)",         # chief collection
        r"(route_|router|choose_pathway|select_pathway)",                 # routing
    ]

    hits = sum(1 for a in anchors if re.search(a, text))
    if hits < 2:
        return (False, text, "state_machine.py does not match expected anchors (won't patch).")

    # Ensure os imported
    if not re.search(r"^\s*import\s+os\s*$", text, flags=re.M):
        # Insert after first import block line
        m = re.search(r"^(import\s+\w+.*|from\s+\w+.*)\n", text, flags=re.M)
        if m:
            insert_at = m.end()
            text = text[:insert_at] + "import os\n" + text[insert_at:]
        else:
            text = "import os\n" + text

    # Ensure orchestrator import
    if "rag_intake_orchestrator" not in text:
        # Insert near other clinical imports
        m = re.search(r"^(from\s+app\.clinical\.[^\n]+\n)+", text, flags=re.M)
        if m:
            insert_at = m.end()
            text = text[:insert_at] + "from app.clinical.rag_intake_orchestrator import build_plan, OrchestratorConfig\n" + text[insert_at:]
        else:
            # Put after os import
            m2 = re.search(r"^\s*import\s+os\s*$", text, flags=re.M)
            if m2:
                insert_at = m2.end()
                text = text[:insert_at] + "\nfrom app.clinical.rag_intake_orchestrator import build_plan, OrchestratorConfig\n" + text[insert_at:]
            else:
                text = "from app.clinical.rag_intake_orchestrator import build_plan, OrchestratorConfig\n" + text

    # Now: insert a branch around where the pathway is selected.
    # We look for a line that assigns pathway_id from router, e.g.:
    #   pathway_id = route_chief_complaint(...)
    #   pathway = router.route(...)
    # If we find a single best match, we inject RAG default mode above it.
    route_pat = re.compile(r"^\s*(\w+)\s*=\s*(?:route_|router\.|choose_pathway|select_pathway)[^\n]*\n", re.M)
    m = route_pat.search(text)
    if not m:
        return (False, text, "Found anchors but could not locate routing assignment line to patch safely.")

    indent = re.match(r"^(\s*)", m.group(0)).group(1)
    injection = (
        f"{indent}# --- CallCare RAG Intake Default Mode (Tier 1) ---\n"
        f"{indent}# If enabled, skip pathway routing and build a retrieval-grounded question plan.\n"
        f"{indent}rag_default = os.getenv('CALLCARE_RAG_INTAKE_DEFAULT', '0') == '1'\n"
        f"{indent}rag_disabled = os.getenv('CALLCARE_RAG_DISABLED', '0') == '1'\n"
        f"{indent}if rag_default and not rag_disabled:\n"
        f"{indent}    # NOTE: state machine must already have collected chief + age + allergies + pregnancy_possible (when relevant).\n"
        f"{indent}    # This code only builds the plan artifacts; the question-asking loop must use the returned plan.\n"
        f"{indent}    self._rag_intake_artifacts = build_plan(\n"
        f"{indent}        chief=self.chief_complaint,\n"
        f"{indent}        demographics=self._rag_demographics(),\n"
        f"{indent}        llm_call_fn=self._llm_call,\n"
        f"{indent}        cfg=OrchestratorConfig(),\n"
        f"{indent}    )\n"
        f"{indent}    # IMPORTANT: from here, caller must iterate over self._rag_intake_artifacts.plan['questions'] deterministically.\n"
        f"{indent}    return self._enter_rag_question_loop()\n"
        f"{indent}# --- End RAG Intake Default Mode ---\n\n"
    )

    # Only patch if we can confirm helper methods exist OR we are willing to add stubs?
    # We do NOT add stubs automatically. We just inject and require the methods exist.
    patched = text[:m.start()] + injection + text[m.start():]
    return (True, patched, "Patched state_machine.py by injecting RAG branch above first routing assignment.")

def main() -> None:
    print("=== CallCare RAG Intake Patch ===")

    for p in FILES:
        if not p.exists():
            print(f"Missing: {p} (skipping)")
            continue
        backup(p)

    sm = Path("app/clinical/state_machine.py")
    if sm.exists():
        t = read(sm)
        ok, newt, msg = try_patch_state_machine(t)
        print("state_machine.py:", msg)
        if ok:
            write(sm, newt)
            print("WROTE patched app/clinical/state_machine.py")
        else:
            print("NO CHANGES applied to app/clinical/state_machine.py")

    print("\nDONE.")
    print("Next: run simulate_text_call with CALLCARE_RAG_INTAKE_DEFAULT=1 after we wire the required helper methods.")
    print("If patch did nothing, we need to inspect your state_machine.py around routing + loop.")

if __name__ == "__main__":
    main()
