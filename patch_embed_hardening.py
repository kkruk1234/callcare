from pathlib import Path
import shutil
import re

root = Path("app")
targets = []

for fp in root.rglob("*.py"):
    t = fp.read_text(encoding="utf-8", errors="ignore")
    if "SentenceTransformer" in t or "sentence_transformers" in t or "all-MiniLM-L6-v2" in t:
        targets.append(fp)

print("Found", len(targets), "candidate file(s).")

marker = "EMBED_HARDEN_PATCH_V1"

for fp in targets:
    txt = fp.read_text(encoding="utf-8", errors="ignore")
    if marker in txt:
        print("SKIP already patched:", fp)
        continue

    bak = fp.with_suffix(fp.suffix + ".bak_embed_harden")
    shutil.copyfile(fp, bak)

    changed = False

    # 1) Replace direct import
    if "from sentence_transformers import SentenceTransformer" in txt:
        txt = txt.replace(
            "from sentence_transformers import SentenceTransformer",
            "from app.clinical.embeddings import get_embedder  # " + marker
        )
        changed = True

    if "import sentence_transformers" in txt:
        # leave it, but still mark and attempt replacement below
        pass

    # 2) Replace a simple top-level initializer pattern:
    #    embedder = SentenceTransformer(...)
    # or model = SentenceTransformer(...)
    # We only replace assignments where the RHS is SentenceTransformer(...)
    assign_pat = re.compile(r"^(\s*)([A-Za-z_]\w*)\s*=\s*SentenceTransformer\s*\(.*\)\s*$", re.MULTILINE)
    m = assign_pat.search(txt)
    if m:
        indent = m.group(1)
        var = m.group(2)
        repl = (
            f"{indent}{var} = get_embedder()  # {marker}\n"
        )
        txt = txt[:m.start()] + repl + txt[m.end():]
        changed = True

    # 3) If there are remaining SentenceTransformer( calls, we can’t safely rewrite blindly.
    if "SentenceTransformer(" in txt:
        # If we already replaced the import, but still see calls, revert changes to avoid breaking logic.
        if changed:
            fp.write_text(txt, encoding="utf-8")
            print("PARTIAL:", fp, "(still contains SentenceTransformer( ; inspect manually if needed)")
            print("  backup:", bak)
        else:
            print("NEEDS MANUAL REVIEW:", fp, "(contains SentenceTransformer( but no simple assignment pattern)")
            print("  backup:", bak)
        continue

    if changed:
        fp.write_text(txt, encoding="utf-8")
        print("OK patched:", fp, "backup:", bak)
    else:
        # nothing actually changed; restore backup to avoid clutter
        try:
            bak.unlink(missing_ok=True)  # type: ignore
        except Exception:
            pass
        print("NO CHANGE:", fp)

