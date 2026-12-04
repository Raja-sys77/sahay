"""tools/delete_person.py - Right-to-Erase Person Removal Tool (W2, Section 12.4 & 22.4)

Usage:
  python3 tools/delete_person.py --id person_01
"""

from __future__ import annotations

import argparse
import os
from typing import Any, Dict, List, Optional

import yaml


def delete_person(person_id: str, enrolled_path: str = "config/enrolled.yaml") -> bool:
    """Remove enrolled person's .npy vector and YAML entry. Returns True if entry existed."""
    enrolled_dir = os.path.dirname(os.path.abspath(enrolled_path))
    removed_any = False
    emb_files_to_remove = [os.path.join(enrolled_dir, "emb", f"{person_id}.npy")]

    if os.path.exists(enrolled_path):
        with open(enrolled_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        entries = list(data.get("enrolled", []))
        remaining: List[Dict[str, Any]] = []
        for entry in entries:
            if str(entry.get("id")) == str(person_id):
                removed_any = True
                emb_rel = entry.get("embedding_file")
                if emb_rel:
                    emb_files_to_remove.append(os.path.join(enrolled_dir, str(emb_rel)))
                    emb_files_to_remove.append(str(emb_rel))
            else:
                remaining.append(entry)

        if removed_any:
            data["enrolled"] = remaining
            with open(enrolled_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, sort_keys=False)

    for path in emb_files_to_remove:
        if os.path.exists(path):
            os.remove(path)
            removed_any = True

    return removed_any


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Delete an enrolled person's face vector and YAML entry")
    parser.add_argument("--id", required=True, help="Person ID to erase (e.g., person_01)")
    parser.add_argument("--enrolled-config", default="config/enrolled.yaml", help="Path to enrolled.yaml")
    args = parser.parse_args(argv)

    removed = delete_person(args.id, enrolled_path=args.enrolled_config)
    if removed:
        print(f"Erased {args.id} from {args.enrolled_config} and removed embedding file.")
    else:
        print(f"No enrolled entry or embedding found for {args.id}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
