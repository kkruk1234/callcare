from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/llm_note_writer.py")

def backup(p: Path) -> None:
    dst = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, dst)
    print(f"Backed up: {p} -> {dst}")

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/llm_note_writer.py")

    backup(P)
    t = P.read_text(encoding="utf-8")

    if "CALLCARE_PHYSICIAN_NOTE_VOICE_V1" in t:
        print("Already patched. No changes.")
        return

    # 1) Insert SYSTEM note voice constant near the top (after imports).
    insert_after = None
    m = re.search(r"from app\.core\.models import EvidenceRef, CallState\s*\n", t)
    if m:
        insert_after = m.end()
    else:
        # fallback: after OpenAI import
        m2 = re.search(r"from openai import OpenAI\s*\n", t)
        if not m2:
            raise SystemExit("Could not find a stable import anchor.")
        insert_after = m2.end()

    voice = """
# ============================
# CALLCARE_PHYSICIAN_NOTE_VOICE_V1
# The AI authors the clinical note in physician voice.
# Async co-signature is a workflow detail and MUST NOT appear in the note prose.
# ============================
CALLCARE_NOTE_SYSTEM_VOICE = \"\"\"You are a practicing physician authoring a clinician-grade medical SOAP note.

WRITE AS THE TREATING CLINICIAN.
Do NOT write as an AI, triage agent, assistant, or decision-support tool.

STYLE:
- Use standard SOAP headers: S:, O:, A:, P:
- Subjective MUST be narrative prose (no bullet points).
- Objective: phone-only limitations; do not invent vitals or exam.
- Assessment: give a working diagnosis and include a concise differential diagnosis when appropriate.
- Plan: write normal plan items, including medications when clinically appropriate (no dosing if unavailable).
- Do NOT include meta-language about governance or review (do NOT say: 'pending review', 'for physician review', 'clinician review', 'suggested', 'consider').
- Do NOT address the reviewer. This is the medical record.

TONE:
- Direct, clinician-like, confident where supported; acknowledge uncertainty only when evidence/data are insufficient.
\"\"\".strip()
"""

    t = t[:insert_after] + "\n" + voice + "\n" + t[insert_after:]

    # 2) Patch _generate_from_prompt to use CALLCARE_NOTE_SYSTEM_VOICE as the system message.
    # We look for the messages block with {"role": "system", ...}
    # Replace that system content with CALLCARE_NOTE_SYSTEM_VOICE.
    sys_msg_pat = re.compile(
        r'(\{\s*"role"\s*:\s*"system"\s*,\s*"content"\s*:\s*)(.*?)(\}\s*,?)',
        re.S
    )

    def repl(m):
        return m.group(1) + "CALLCARE_NOTE_SYSTEM_VOICE" + m.group(3)

    # Only replace the first system message occurrence in _generate_from_prompt
    # (conservative in case other functions also use system messages)
    t2, n = sys_msg_pat.subn(repl, t, count=1)
    if n != 1:
        raise SystemExit("Could not patch system message in _generate_from_prompt (pattern mismatch).")

    t = t2

    # 3) Optional: remove a few triage-y phrases in prompt templates if present (safe no-op if not found).
    # This does NOT change clinical logic; it prevents the model from copying these phrases verbatim.
    triage_phrases = [
        "pending clinician review",
        "for clinician review",
        "for physician review",
        "reviewer to confirm",
        "reviewer check",
    ]
    for ph in triage_phrases:
        t = re.sub(re.escape(ph), "", t, flags=re.I)

    P.write_text(t, encoding="utf-8")
    print("Patched llm_note_writer.py: physician-authored note voice enforced via system message.")

if __name__ == "__main__":
    main()
