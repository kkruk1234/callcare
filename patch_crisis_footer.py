from pathlib import Path
import shutil

p = Path("app/clinical/note_builder.py")
bak = p.with_suffix(".py.bak_crisis_footer_MULTILINE_V3")
shutil.copyfile(p, bak)

txt = p.read_text(encoding="utf-8", errors="ignore")

marker = "CRISIS_SUMMARY_FOOTER_MULTILINE_V3"
if marker in txt:
    print("Already patched.")
    raise SystemExit(0)

lines = txt.splitlines(True)

# Find the line where the call begins
start = None
for i, ln in enumerate(lines):
    if "patient_summary" in ln and "generate_patient_summary" in ln and "(" in ln:
        start = i
        break

if start is None:
    raise SystemExit("ERROR: Could not find start of patient_summary = generate_patient_summary(")

indent = lines[start].split("p")[0]

# Now find where the call ends by counting parentheses from the first '(' onward
paren = 0
seen_open = False
end = None

for j in range(start, min(start + 200, len(lines))):
    ln = lines[j]
    # Count parentheses char-by-char
    for ch in ln:
        if ch == "(":
            paren += 1
            seen_open = True
        elif ch == ")":
            paren -= 1
            if seen_open and paren == 0:
                end = j
                break
    if end is not None:
        break

if end is None:
    # Print a little context to help if needed
    ctx = "".join(lines[start:start+40])
    print("ERROR: Could not find end of generate_patient_summary(...) call via paren counting.")
    print("CONTEXT >>>")
    print(ctx)
    print("<<< CONTEXT")
    raise SystemExit(2)

insert = (
    f"\n{indent}# {marker}\n"
    f"{indent}try:\n"
    f"{indent}    _pid = str((state.symptoms.get('_pathway') or {{}}).get('id') or '')\n"
    f"{indent}except Exception:\n"
    f"{indent}    _pid = ''\n"
    f"{indent}if _pid == 'depression_crisis':\n"
    f"{indent}    patient_summary = patient_summary + \"\\n\\n\" + (\n"
    f"{indent}        \"If you feel you might harm yourself or you are not safe, call 911 now. \"\n"
    f"{indent}        \"In the U.S., you can call or text 988 to reach the Suicide & Crisis Lifeline. \"\n"
    f"{indent}        \"If possible, do not stay alone and reach out to someone you trust.\"\n"
    f"{indent}    )\n"
)

# Insert immediately after the line that completes the call (safe)
lines.insert(end + 1, insert)

p.write_text("".join(lines), encoding="utf-8")
print("OK: Crisis footer inserted safely (paren-counting).")
print("Backup:", bak)
