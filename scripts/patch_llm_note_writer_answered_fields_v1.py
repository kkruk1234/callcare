from __future__ import annotations
import shutil, time
from pathlib import Path

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/llm_note_writer.py")

TAG = "CALLCARE_ANSWERED_FIELDS_GUARD_V1"

CRITICAL_RULES = """CRITICAL RULES (DO NOT VIOLATE):
- You may ONLY state symptoms, negatives, history, or treatments that are explicitly present in the structured answers provided below.
- If something was not asked, you MUST NOT state or imply it. Either omit it or write "Not assessed."
- Do NOT infer or assume typical findings. Do NOT invent negatives.
- Allergy phrasing rule:
  - If allergies == 'none' or empty: you may say "No known drug allergies."
  - If allergies is non-empty: list the allergy(ies) plainly and DO NOT say "no known allergies."
"""

def backup(p: Path) -> None:
    b = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, b)
    print(f"Backed up: {p} -> {b}")

def main() -> None:
    if not P.exists():
        raise SystemExit("Missing app/clinical/llm_note_writer.py")

    txt = P.read_text(encoding="utf-8").splitlines()

    # Anchor: line containing the call to build_prompt inside generate_note
    needle = "prompt = build_prompt(state, evidence)"
    idx = None
    for i, ln in enumerate(txt):
        if needle in ln:
            idx = i
            break
    if idx is None:
        raise SystemExit("Could not find anchor: prompt = build_prompt(state, evidence)")

    # Guard: don't apply twice
    if any(TAG in ln for ln in txt[max(0, idx-40): min(len(txt), idx+80)]):
        print("Already patched (guard tag present). No changes.")
        return

    # Determine indentation level of that line
    indent = txt[idx].split("p")[0]  # leading whitespace before 'prompt'
    ins = indent

    block = [
        f"{ins}# --- {TAG} ---",
        f"{ins}# Prepend strict non-hallucination rules and pass machine-readable answered fields.",
        f"{ins}sx = getattr(state, 'symptoms', None) or {{}}",
        f"{ins}ans = {{}}",
        f"{ins}if isinstance(sx, dict):",
        f"{ins}    a = sx.get('_answers', {{}})",
        f"{ins}    if isinstance(a, dict):",
        f"{ins}        ans = dict(a)",
        f"{ins}allergies_val = ''",
        f"{ins}if isinstance(ans.get('allergies'), str):",
        f"{ins}    allergies_val = ans.get('allergies') or ''",
        f"{ins}elif getattr(state, 'allergies', None) is not None:",
        f"{ins}    allergies_val = str(getattr(state, 'allergies')).strip()",
        f"{ins}# Normalize allergy sentinel",
        f"{ins}allergies_norm = (allergies_val or '').strip()",
        f"{ins}if allergies_norm.lower() in ('no', 'none', 'nope', 'n'):",
        f"{ins}    allergies_norm = 'none'",
        f"{ins}# Ensure allergies is reflected in answers for the LLM contract",
        f"{ins}if allergies_norm:",
        f"{ins}    ans['allergies'] = allergies_norm",
        f"{ins}answered_lines = []",
        f"{ins}for k in sorted(ans.keys()):",
        f"{ins}    v = ans.get(k)",
        f"{ins}    answered_lines.append(f\"- {k}: {v}\")",
        f"{ins}answered_block = \"\\n\".join(answered_lines) if answered_lines else \"(none)\"",
        f"{ins}guard = {CRITICAL_RULES!r}",
        f"{ins}prompt = guard + \"\\n\\nANSWERED_FIELDS (anything not listed here was NOT ASKED):\\n\" + answered_block + \"\\n\\n\" + prompt",
        f"{ins}# --- END {TAG} ---",
        "",
    ]

    # Insert immediately AFTER the prompt assignment line
    txt[idx+1:idx+1] = block

    backup(P)
    P.write_text("\n".join(txt) + "\n", encoding="utf-8")
    print("Patched llm_note_writer.py: added strict ANSWERED_FIELDS guard + allergy phrasing rule.")

if __name__ == "__main__":
    main()
