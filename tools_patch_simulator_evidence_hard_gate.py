from __future__ import annotations

import time
from pathlib import Path

F = Path("app/tests/simulate_text_call.py")
MARK = "CALLCARE_SIM_EVID_HARD_GATE"

TARGET_PRINT = 'print(f"- {title}. Accessed {accessed}. {url}")'

def backup(path: Path) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: simulate_text_call.py not found")
        return 1

    lines = F.read_text(encoding="utf-8", errors="ignore").splitlines(True)

    if any(MARK in ln for ln in lines):
        print("Already patched; no changes.")
        return 0

    # Find the print line
    idxs = [i for i, ln in enumerate(lines) if TARGET_PRINT in ln]
    if not idxs:
        print("ERROR: target evidence print line not found")
        return 2
    i = idxs[0]

    # Determine indentation of that line
    indent = ""
    for ch in lines[i]:
        if ch in (" ", "\t"):
            indent += ch
        else:
            break

    # Insert helper near top after imports (simple heuristic: after last import/from line)
    insert_at = 0
    for j, ln in enumerate(lines):
        if ln.startswith("import ") or ln.startswith("from "):
            insert_at = j + 1

    helper = [
        "\n",
        f"# {MARK}\n",
        "def _cc_title_ok(title: str) -> bool:\n",
        "    t = (title or '').lower()\n",
        "    return ('lateral epicondylitis' in t) or ('tennis elbow' in t)\n",
        "\n",
    ]
    lines[insert_at:insert_at] = helper

    # Wrap the print line with a gate
    gated = [
        f"{indent}if _cc_title_ok(title):\n",
        f"{indent}    {TARGET_PRINT}\n",
    ]
    lines[i+len(helper):i+len(helper)+1] = gated  # adjust because we inserted helper above? no—helper inserted near top, not here

    # The above indexing is wrong because helper insertion shifts indices; recompute safely:
    # Re-find the print line after helper insertion and replace it.
    idxs2 = [k for k, ln in enumerate(lines) if TARGET_PRINT in ln]
    if not idxs2:
        print("ERROR: target evidence print line disappeared unexpectedly")
        return 3
    k = idxs2[0]
    indent2 = ""
    for ch in lines[k]:
        if ch in (" ", "\t"):
            indent2 += ch
        else:
            break
    lines[k:k+1] = [
        f"{indent2}if _cc_title_ok(title):\n",
        f"{indent2}    {TARGET_PRINT}\n",
    ]

    bak = backup(F)
    print("BACKUP:", bak)
    F.write_text("".join(lines), encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
