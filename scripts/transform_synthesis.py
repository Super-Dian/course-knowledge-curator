#!/usr/bin/env python3
"""Apply a named, idempotent transform to synthesis.json (dry-run by default).

Supported transforms are in transforms.TRANSFORMS (currently key_points_inline_math).
With --write, a timestamped backup is written under <synthesis-dir>/history/.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import json
import sys
from pathlib import Path

from ckw_utils import atomic_write_text
from transforms import TRANSFORMS


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("synthesis")
    ap.add_argument("--transform", required=True, choices=sorted(TRANSFORMS))
    ap.add_argument("--write", action="store_true", help="write changes (default: dry-run)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    path = Path(args.synthesis).resolve()
    raw = path.read_text(encoding="utf-8")
    syn = json.loads(raw)
    original = copy.deepcopy(syn)
    result = TRANSFORMS[args.transform](syn, {})
    new_syn = result["synthesis"] if isinstance(result, dict) and "synthesis" in result else result
    changes = int(result.get("changes", 0)) if isinstance(result, dict) else 0
    preview = []
    if changes:
        for before, after in zip(original.get("concepts", []), new_syn.get("concepts", [])):
            if before.get("key_points") != after.get("key_points"):
                preview.append({"concept": after.get("name"), "before": before.get("key_points"),
                                "after": after.get("key_points")})
                if len(preview) >= 5:
                    break
    backup = None
    if args.write and changes:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = path.parent / "history" / f"synthesis-{stamp}.json"
        atomic_write_text(backup_path, raw)
        atomic_write_text(path, json.dumps(new_syn, ensure_ascii=False, indent=1))
        backup = str(backup_path)
    out = {"ok": True, "transform": args.transform, "changes": changes,
           "written": bool(args.write and changes), "backup": backup,
           "preview": preview}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"{args.transform}: changes={changes} written={out['written']}")
        for item in preview:
            print(f"  [{item['concept']}]")
            print(f"    before: {item['before']}")
            print(f"    after:  {item['after']}")
    if args.write and not changes:
        print("no changes; file untouched")


if __name__ == "__main__":
    main()
