from __future__ import annotations

import re, time
from pathlib import Path

F = Path("app/core/models.py")
MARK = "CALLCARE_ADD_STATE_DX_FIELDS_V1"

def backup(path: Path) -> Path:
    ts=time.strftime("%Y%m%d_%H%M%S")
    bak=path.with_suffix(path.suffix + f".bak_{MARK}_{ts}")
    bak.write_text(path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return bak

def main() -> int:
    if not F.exists():
        print("ERROR: app/core/models.py not found")
        return 1

    s = F.read_text(encoding="utf-8", errors="ignore")
    if MARK in s:
        print("Already patched; no changes.")
        return 0

    # Ensure Optional is imported
    if "from typing import" in s and "Optional" not in s:
        s = re.sub(r"(from typing import [^\n]+)\n", r"\1, Optional\n", s, count=1)
    elif "Optional" not in s:
        # Insert a conservative typing import if missing
        s = "from typing import Optional\n" + s

    # Locate CallState class header
    m = re.search(r"^class\s+CallState\b.*?:\s*$", s, flags=re.MULTILINE)
    if not m:
        print("ERROR: Could not find class CallState in app/core/models.py")
        return 2

    # Find insertion point: after class header line
    class_line_start = m.start()
    class_line_end = s.find("\n", class_line_start)
    if class_line_end == -1:
        print("ERROR: unexpected EOF after CallState header")
        return 3
    insert_pos = class_line_end + 1

    # Determine indentation for fields (assume 4 spaces)
    indent = " " * 4

    # If fields already exist, do nothing
    if re.search(r"^\s+pathway_id\s*:", s, flags=re.MULTILINE):
        print("CallState already has pathway_id; skipping field insert.")
        # still add marker
        s += f"\n# {MARK}\n"
        F.write_text(s, encoding="utf-8")
        return 0

    fields_block = (
        f"{indent}# {MARK}\n"
        f"{indent}# Persisted routing/diagnosis context for evidence gating + note writing\n"
        f"{indent}pathway_id: Optional[str] = None\n"
        f"{indent}pathway_label: Optional[str] = None\n"
        f"{indent}working_diagnosis: Optional[str] = None\n\n"
    )

    s = s[:insert_pos] + fields_block + s[insert_pos:]

    bak = backup(F)
    print("BACKUP:", bak)
    F.write_text(s, encoding="utf-8")
    print("PATCHED:", F)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
