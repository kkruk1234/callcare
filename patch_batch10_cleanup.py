from pathlib import Path
import shutil

SM = Path("app/clinical/state_machine.py")
if not SM.exists():
    raise SystemExit("ERROR: app/clinical/state_machine.py not found")

bak = SM.with_suffix(".py.bak_batch10_cleanup")
shutil.copyfile(SM, bak)

txt = SM.read_text(encoding="utf-8", errors="ignore")

marker = "BATCH10_CLEANUP_V1"
if marker in txt:
    print("Already patched:", marker)
    print("Backup (unchanged):", bak)
    raise SystemExit(0)

needles = [
    "    # BATCH10_ROUTING_GUARDS_V1",
]
if not any(n in txt for n in needles):
    raise SystemExit("ERROR: Could not find BATCH10_ROUTING_GUARDS_V1 in state_machine.py (Batch 10 guards not installed?)")

# Insert our cleanup guards immediately after the Batch 10 marker line
insert_after = "    # BATCH10_ROUTING_GUARDS_V1\n"
i = txt.find(insert_after)
if i == -1:
    raise SystemExit("ERROR: Could not find exact insertion line for BATCH10_ROUTING_GUARDS_V1")

patch = (
    f"    # {marker}\n"
    f"    # Cleanup: catch common real-patient phrasing misses\n"
    f"\n"
    f"    # Angioedema: plural phrasing (\"lips and tongue are swelling\")\n"
    f"    if (('lip' in chief_l or 'lips' in chief_l) and ('tongue' in chief_l) and ('swelling' in chief_l or 'swollen' in chief_l)):\n"
    f"        return {{\"id\": \"angioedema_lip_tongue\", \"score\": 999}}\n"
    f"\n"
    f"    # Pneumonia-like: cough + fever/chills + worsening shortness of breath\n"
    f"    if ('cough' in chief_l) and any(k in chief_l for k in ['fever', 'chills']) and any(k in chief_l for k in ['more short of breath', 'short of breath today', 'hard to breathe', 'breathing worse', 'worse today']):\n"
    f"        # Prefer pneumonia_possible if present in your pathways list; otherwise keep cough_uri\n"
    f"        return {{\"id\": \"pneumonia_possible\", \"score\": 999}}\n"
    f"\n"
    f"    # Eye discharge/crusting: goopy, stuck shut, crusting (avoid misrouting)\n"
    f"    if ('eye' in chief_l) and any(k in chief_l for k in ['goopy', 'crusting', 'stuck shut', 'stuck shut in the morning', 'yellow discharge', 'pus', 'matting']):\n"
    f"        # If you have conjunctivitis_bacterial pathway, route there; else route to red_eye\n"
    f"        return {{\"id\": \"conjunctivitis_bacterial\", \"score\": 999}}\n"
    f"\n"
    f"    # Male dysuria + systemic symptoms: chills/fever suggests complicated UTI / kidney infection\n"
    f"    if any(k in chief_l for k in ['man', 'male']) and any(k in chief_l for k in ['burning', 'burns when i pee', 'painful urination', 'dysuria']) and any(k in chief_l for k in ['chills', 'fever']):\n"
    f"        return {{\"id\": \"uti_complicated\", \"score\": 999}}\n"
    f"\n"
)

txt2 = txt[: i + len(insert_after)] + patch + txt[i + len(insert_after):]
SM.write_text(txt2, encoding="utf-8")

print("OK: Installed", marker)
print("Backup:", bak)
