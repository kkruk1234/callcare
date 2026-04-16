from pathlib import Path
import shutil
import time
import re

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

START = "# --- CALLCARE_RAG_HARD_CUTOVER_V1 ---"
END = "# --- END CALLCARE_RAG_HARD_CUTOVER_V1 ---"

def backup(p):
    b = p.with_suffix(p.suffix + f".bak_{TS}")
    shutil.copy2(p, b)
    print(f"Backed up: {p} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("state_machine.py not found")

    txt = P.read_text(encoding="utf-8")

    # 1) Remove any existing hard-cutover block (bad or good)
    block_re = re.compile(
        rf"\n?\s*{re.escape(START)}.*?{re.escape(END)}\s*\n?",
        re.S
    )
    txt, n = block_re.subn("\n", txt)
    print(f"Removed existing hard-cutover blocks: {n}")

    # 2) Find _pick_pathway definition
    lines = txt.splitlines()
    fn_idx = None
    for i, ln in enumerate(lines):
        if ln.startswith("def _pick_pathway"):
            fn_idx = i
            break
    if fn_idx is None:
        raise SystemExit("_pick_pathway not found")

    # 3) Find the line with the colon ending the def
    def_line = lines[fn_idx]
    indent = re.match(r"^(\s*)", def_line).group(1)
    body_indent = indent + " " * 4

    # Insert immediately after def line
    insert = [
        body_indent + START,
        body_indent + "import os",
        body_indent + "if os.getenv('CALLCARE_RAG_MODE', '1') == '1':",
        body_indent + "    return {'id': 'rag_intake', 'score': 999}",
        body_indent + END,
        "",
    ]

    lines[fn_idx + 1:fn_idx + 1] = insert

    out = "\n".join(lines) + "\n"
    backup(P)
    P.write_text(out, encoding="utf-8")
    print("Repaired RAG hard cutover indentation inside _pick_pathway().")

if __name__ == "__main__":
    main()
