from pathlib import Path
import re, shutil, time

TS = time.strftime("%Y%m%d_%H%M%S")
P = Path("app/clinical/llm_note_writer.py")

def backup():
    b = P.with_suffix(P.suffix + f".bak_{TS}")
    shutil.copy2(P, b)
    print(f"Backed up: {P} -> {b}")

def main():
    if not P.exists():
        raise SystemExit("Missing app/clinical/llm_note_writer.py")

    s = P.read_text(encoding="utf-8")

    if "CALLCARE_EVIDENCE_DICTS_V1" in s:
        print("Already patched. No changes.")
        return

    # Replace the whole _evidence_text() function body.
    m = re.search(r"^def _evidence_text\(evidence:.*?\n(?=^def |\Z)", s, flags=re.M | re.S)
    if not m:
        raise SystemExit("Could not locate _evidence_text(...) in llm_note_writer.py")

    new_fn = r'''
# --- CALLCARE_EVIDENCE_DICTS_V1 ---
def _evidence_text(evidence) -> str:
    """
    Render evidence blocks for the LLM prompt.
    Supports either:
      - EvidenceRef-like objects (attrs: key/title/url/publisher/date/text)
      - dict chunks from app.rag.retrieve (keys: title/url/text/source/score)
    """
    if not evidence:
        return ""

    lines = []
    for i, e in enumerate(evidence, start=1):
        # Dict support
        if isinstance(e, dict):
            key = str(e.get("key") or f"EVID_{i}").strip()
            title = str(e.get("title") or "").strip()
            url = str(e.get("url") or "").strip()
            publisher = str(e.get("publisher") or "").strip()
            date = str(e.get("date") or "").strip()
            text = str(e.get("text") or "").strip()
        else:
            key = str(getattr(e, "key", "") or f"EVID_{i}").strip()
            title = str(getattr(e, "title", "") or "").strip()
            url = str(getattr(e, "url", "") or "").strip()
            publisher = str(getattr(e, "publisher", "") or "").strip()
            date = str(getattr(e, "date", "") or "").strip()
            text = str(getattr(e, "text", "") or "").strip()

        hdr = f"{key}: {title}".strip(": ").strip()
        if publisher:
            hdr += f" [{publisher}]"
        if date:
            hdr += f" ({date})"

        lines.append(hdr)
        if url:
            lines.append(url)
        if text:
            # Keep prompt size sane
            t = text.replace("\r", " ").strip()
            if len(t) > 1800:
                t = t[:1800] + "…"
            lines.append(t)
        lines.append("---")

    return "\n".join(lines).strip()
# --- END CALLCARE_EVIDENCE_DICTS_V1 ---
'''.lstrip("\n")

    s2 = s[:m.start()] + new_fn + s[m.end():]

    P.write_text(s2, encoding="utf-8")
    print("Patched llm_note_writer.py to support dict evidence.")
    print("DONE.")

if __name__ == "__main__":
    backup()
    main()
