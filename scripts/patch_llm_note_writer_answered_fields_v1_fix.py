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

    lines = P.read_text(encoding="utf-8").splitlines()

    anchor = "prompt = build_prompt(state, evidence)"
    idx = None
    for i, ln in enumerate(lines):
        if anchor in ln:
            idx = i
            break
    if idx is None:
        raise SystemExit("Could not find anchor: prompt = build_prompt(state, evidence)")

    if any(TAG in ln for ln in lines[max(0, idx-50): idx+80]):
        print("Already patched (guard present). No changes.")
        return

    indent = lines[idx][:len(lines[idx]) - len(lines[idx].lstrip())]

    block = [
        f"{indent}# --- {TAG} ---",
        f"{indent}sx = getattr(state, 'symptoms', None) or {{}}",
        f"{indent}ans = {{}}",
        f"{indent}if isinstance(sx, dict):",
        f"{indent}    a = sx.get('_answers', {{}})",
        f"{indent}    if isinstance(a, dict):",
        f"{indent}        ans = dict(a)",
        f"{indent}# Normalize allergies for prompt contract",
        f"{indent}allergies_val = ''",
        f"{indent}if isinstance(ans.get('allergies'), str):",
        f"{indent}    allergies_val = ans.get('allergies') or ''",
        f"{indent}elif getattr(state, 'allergies', None) is not None:",
        f"{indent}    allergies_val = str(getattr(state, 'allergies')).strip()",
        f"{indent}allergies_norm = (allergies_val or '').strip()",
        f"{indent}if allergies_norm.lower() in ('no', 'none', 'nope', 'n'):",
        f"{indent}    allergies_norm = 'none'",
        f"{indent}if allergies_norm:",
        f"{indent}    ans['allergies'] = allergies_norm",
        f"{indent}answered_lines = []",
        f"{indent}for key in sorted(ans.keys()):",
        f"{indent}    answered_lines.append('- ' + str(key) + ': ' + str(ans.get(key)))",
        f"{indent}answered_block = '\\n'.join(answered_lines) if answered_lines else '(none)'",
        f"{indent}guard = {CRITICAL_RULES!r}",
        f"{indent}prompt = guard + '\\n\\nANSWERED_FIELDS (anything not listed here was NOT ASKED):\\n' + answered_block + '\\n\\n' + prompt",
        f"{indent}# --- END {TAG} ---",
        "",
    ]

    lines[idx+1:idx+1] = block

    backup(P)
    P.write_text(\"\\n\".join(lines) + \"\\n\", encoding=\"utf-8\")
    print(\"Patched llm_note_writer.py with strict ANSWERED_FIELDS guard.\")

if __name__ == '__main__':
    main()
