from pathlib import Path
import shutil, time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/state_machine.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("Missing app/clinical/state_machine.py")

    lines = P.read_text(encoding="utf-8").splitlines()

    # 1) Remove any line that literally contains "\1"
    cleaned = []
    removed = 0
    for ln in lines:
        if r"\1" in ln:
            removed += 1
            continue
        cleaned.append(ln)
    if removed:
        print(f"Removed lines containing literal \\\\1: {removed}")
    lines = cleaned

    # 2) Ensure we have the helper function _seed_domain_questions
    has_helper = any("def _seed_domain_questions" in ln for ln in lines)
    if not has_helper:
        raise SystemExit("Missing _seed_domain_questions(). Your previous patch didn't insert the helper. Stop and paste the top of state_machine.py.")

    # 3) Wire into process_answer CHIEF stage by simple search
    # Find:
    # if state.stage == "CHIEF":
    #     state.chief_complaint = ...
    # Insert after that assignment line:
    inserted = False
    out = []
    i = 0
    while i < len(lines):
        out.append(lines[i])
        if lines[i].strip() == 'if state.stage == "CHIEF":':
            # look ahead a few lines for chief_complaint assignment
            j = i + 1
            while j < len(lines) and j <= i + 8:
                out.append(lines[j])
                if "state.chief_complaint" in lines[j]:
                    # determine indent from that line
                    indent = lines[j][:len(lines[j]) - len(lines[j].lstrip())]
                    # check if next line already calls seed
                    next_line = lines[j+1] if (j+1) < len(lines) else ""
                    if "_seed_domain_questions(state)" not in next_line:
                        out.append(indent + "_seed_domain_questions(state)")
                        inserted = True
                    # continue copying remaining lookahead lines
                    i = j
                    break
                j += 1
        i += 1

    if not inserted:
        print("Did not insert seeding call (it may already be present).")

    backup()
    P.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("Rewrote state_machine.py: removed stray backref lines and ensured CHIEF seeds domain questions.")

if __name__ == "__main__":
    main()
