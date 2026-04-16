from pathlib import Path
import shutil
import re

p = Path("app/clinical/decision_engine.py")
bak = p.with_suffix(".py.bak_batch11_dispo")
shutil.copyfile(p, bak)
txt = p.read_text(encoding="utf-8", errors="ignore")

marker = "BATCH11_DISPOSITIONS_V1"
if marker in txt:
    print("Already patched", marker)
    print("Backup:", bak)
    raise SystemExit(0)

anchor = "\n    # otherwise keep whatever original decide() chose\n    return decision\n"
if anchor not in txt:
    raise SystemExit("ERROR: Wrapper anchor not found. You need the strong decide wrapper installed.")

block = r'''
    # ============================
    # BATCH11_DISPOSITIONS_V1
    # ============================
    if pid == "epistaxis_nosebleed":
        if bool(sx.get("heavy_bleeding")) and bool(sx.get("faint_or_weak")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("heavy_bleeding")) or bool(sx.get("faint_or_weak")):
            return _set_disposition(decision, "urgent_today")
        if bool(sx.get("anticoagulant")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "self_care")

    if pid == "gi_bleed_possible":
        if bool(sx.get("large_or_melena")) or bool(sx.get("shock_signs")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("anticoagulant")):
            return _set_disposition(decision, "ed_now")
        return _set_disposition(decision, "urgent_today")

    if pid == "urinary_retention":
        if bool(sx.get("neuro_redflags")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("severe_suprapubic_pain")):
            return _set_disposition(decision, "ed_now")
        return _set_disposition(decision, "urgent_today")

    if pid == "dental_abscess":
        if bool(sx.get("airway_or_swallow")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("face_or_jaw_swelling")) or bool(sx.get("fever")) or bool(sx.get("immunocompromised")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "urgent_today")

    if pid == "pneumonia_adult_possible":
        if bool(sx.get("sob_severe")) or bool(sx.get("danger_signs")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("pleuritic_or_hemoptysis")):
            return _set_disposition(decision, "urgent_today")
        if bool(sx.get("high_risk")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "urgent_today")

    if pid == "bacterial_sinusitis_possible":
        if bool(sx.get("orbital_or_neuro")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("severe_pain_or_fever")) or bool(sx.get("double_worsening")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "self_care")

    if pid == "hordeolum_stye":
        if bool(sx.get("vision_change")) or bool(sx.get("fever_or_spreading")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "self_care")

    if pid == "migraine_headache":
        if bool(sx.get("worst_or_thunderclap")) or bool(sx.get("neuro_redflags")) or bool(sx.get("fever_stiff_neck")):
            return _set_disposition(decision, "ed_now")
        return _set_disposition(decision, "self_care")

    if pid == "sciatica":
        if bool(sx.get("bladder_issue")) or bool(sx.get("saddle_numb")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("leg_weakness")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "self_care")

    if pid == "allergic_reaction_non_anaphylaxis":
        # If airway symptoms appear, treat as ED (even if routed here)
        if bool(sx.get("airway_symptoms")) or bool(sx.get("systemic")):
            return _set_disposition(decision, "ed_now")
        if bool(sx.get("angioedema")):
            return _set_disposition(decision, "urgent_today")
        return _set_disposition(decision, "self_care")
'''

txt2 = txt.replace(anchor, "\n" + block + anchor, 1)
p.write_text(txt2, encoding="utf-8")
print("OK: Installed", marker)
print("Backup:", bak)
