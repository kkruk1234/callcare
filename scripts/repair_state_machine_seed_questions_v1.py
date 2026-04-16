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

    # 1) Remove the literal broken backreference line if present
    txt2 = txt.replace(r"\1    _seed_domain_questions(state)", "    _seed_domain_questions(state)\n")
    # Also remove any stray line that literally starts with "\1"
    lines = txt2.splitlines()
    cleaned = []
    removed = 0
    for ln in lines:
        if ln.lstrip().startswith(r"\1"):
            removed += 1
            continue
        cleaned.append(ln)
    txt2 = "\n".join(cleaned) + "\n"
    if removed:
        print(f"Removed stray literal backreference lines: {removed}")

    # 2) Ensure CHIEF stage calls _seed_domain_questions(state) exactly once
    # Find the CHIEF stage block in process_answer
    pat_chief_assign = re.compile(
        r'(if\s+state\.stage\s*==\s*"CHIEF"\s*:\s*\n)'
        r'(\s+state\.chief_complaint\s*=\s*t\s*\n)',
        re.M
    )

    m = pat_chief_assign.search(txt2)
    if not m:
        raise SystemExit("Could not find CHIEF stage chief_complaint assignment in process_answer()")

    # Determine indent of the chief assignment line
    chief_line = m.group(2)
    indent = re.match(r"^(\s+)", chief_line).group(1)

    # If already present right after, do nothing; else insert
    after = txt2[m.end():m.end()+200]
    if "_seed_domain_questions(state)" in after.splitlines()[:5]:
        print("CHIEF stage already calls _seed_domain_questions(state).")
        out = txt2
    else:
        insert = indent + "_seed_domain_questions(state)\n"
        out = txt2[:m.end()] + insert + txt2[m.end():]
        print("Inserted _seed_domain_questions(state) into CHIEF stage.")

    backup()
    P.write_text(out, encoding="utf-8")
    print("Repaired state_machine.py seeding wiring.")

if __name__ == "__main__":
    main()
