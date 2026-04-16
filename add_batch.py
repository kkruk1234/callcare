#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List


PATHWAYS_DIR = Path("app/clinical/pathways")
EVID_ROOT = Path("data/sources/pathways")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_text(path: Path, text: str, *, dry_run: bool) -> None:
    if dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, obj: Any, *, dry_run: bool) -> None:
    _write_text(path, json.dumps(obj, indent=2) + "\n", dry_run=dry_run)


def _exists_yaml(pid: str) -> bool:
    return (PATHWAYS_DIR / f"{pid}.yaml").exists()


def _add_one(item: Dict[str, Any], *, dry_run: bool) -> Dict[str, str]:
    """
    Expected item shape:
      {
        "id": "some_pathway",
        "yaml": "id: ...",
        "evidence": {
            "title": "...",
            "url": "https://..."
        }
      }
    """
    pid = str(item.get("id") or "").strip()
    yml = str(item.get("yaml") or "").rstrip() + "\n"
    evid = item.get("evidence") or {}
    title = str(evid.get("title") or f"{pid} references (starter)")
    url = str(evid.get("url") or "")

    if not pid:
        return {"id": "", "status": "ERROR missing id"}
    if not yml.strip():
        return {"id": pid, "status": "ERROR missing yaml"}

    yaml_path = PATHWAYS_DIR / f"{pid}.yaml"
    evid_dir = EVID_ROOT / pid
    manifest_path = evid_dir / "manifest.json"
    starter_doc_path = evid_dir / f"{pid}_starter.json"

    # YAML: never overwrite
    if yaml_path.exists():
        yaml_status = "SKIP exists"
    else:
        _write_text(yaml_path, yml if yml.endswith("\n") else (yml + "\n"), dry_run=dry_run)
        yaml_status = "ADD"

    # Evidence manifest: create if missing (don’t overwrite)
    if manifest_path.exists():
        manifest_status = "SKIP exists"
    else:
        manifest = {
            "pathway_id": pid,
            "sources": [
                {
                    "id": f"{pid}_ref",
                    "source_id": f"{pid}_ref",
                    "title": title,
                    "url": url,
                    "type": "guideline_or_reference",
                }
            ],
        }
        _write_json(manifest_path, manifest, dry_run=dry_run)
        manifest_status = "ADD"

    # Starter doc: create if missing (don’t overwrite)
    if starter_doc_path.exists():
        doc_status = "SKIP exists"
    else:
        doc = {
            "title": f"{pid} (starter evidence summary)",
            "source_id": f"{pid}_starter",
            "url": url,
            "text": (
                "STARTER EVIDENCE SUMMARY (placeholder)\n"
                "Replace this with real fetched guideline snippets via the manifest fetcher.\n"
            ),
        }
        _write_json(starter_doc_path, doc, dry_run=dry_run)
        doc_status = "ADD"

    return {
        "id": pid,
        "yaml": yaml_status,
        "manifest": manifest_status,
        "starter_doc": doc_status,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Add CallCare YAML pathways + evidence stubs safely (no overwrites).")
    ap.add_argument("batch_json", help="Path to batch JSON file (list of pathway objects).")
    ap.add_argument("--dry-run", action="store_true", help="Preview changes without writing files.")
    args = ap.parse_args()

    batch_path = Path(args.batch_json)
    if not batch_path.exists():
        raise SystemExit(f"ERROR: batch file not found: {batch_path}")

    data = _read_json(batch_path)
    if not isinstance(data, list):
        raise SystemExit("ERROR: batch JSON must be a LIST of pathway objects")

    PATHWAYS_DIR.mkdir(parents=True, exist_ok=True)
    EVID_ROOT.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            results.append({"id": "", "status": "ERROR item not an object"})
            continue
        results.append(_add_one(item, dry_run=args.dry_run))

    # Print summary
    add_count = sum(1 for r in results if r.get("yaml") == "ADD")
    skip_count = sum(1 for r in results if r.get("yaml") == "SKIP exists")
    err_count = sum(1 for r in results if "ERROR" in (r.get("status") or "") or "ERROR" in (r.get("yaml") or ""))

    print(f"RESULTS: added={add_count} skipped={skip_count} errors={err_count} dry_run={bool(args.dry_run)}")
    for r in results:
        pid = r.get("id", "")
        if not pid:
            print(" - ERROR item missing id")
            continue
        print(f" - {pid}: yaml={r.get('yaml')} manifest={r.get('manifest')} starter_doc={r.get('starter_doc')}")


if __name__ == "__main__":
    main()
