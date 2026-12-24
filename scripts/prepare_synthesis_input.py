#!/usr/bin/env python3
"""Prepare a compact synthesis input from extraction JSON files."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractions", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    files = sorted(Path(args.extractions).glob("*.json"))
    decks = []
    item_ids = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        if "pages" not in d:
            continue
        items = []
        for p in d["pages"]:
            for i in p["knowledge_items"]:
                item_ids.append(i["id"])
                items.append({
                    "id": i["id"], "page": p["page_number"], "type": i["type"],
                    "name": i["name"], "statement": i["statement"],
                    "details": i.get("details", []),
                    "formulas": [x.get("latex", "") for x in i.get("formulas", []) if isinstance(x, dict)],
                    "conditions": i.get("conditions", []),
                    "example": i.get("example"),
                    "source": i.get("source"),
                    "related": i.get("related", []),
                    "exam": i["exam"], "needs_review": i["needs_review"],
                })
        decks.append({
            "source_file": d["source_file"], "course": d.get("course"), "chapter": d.get("chapter"),
            "page_count": d["page_count"], "deck_concepts": d.get("concepts", []),
            "deck_relations": d.get("relations", []), "items": items,
        })
    payload = {"decks": decks, "item_ids": item_ids}
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {args.out}: decks={len(decks)} items={len(item_ids)} "
          f"deck_concepts={sum(len(d['deck_concepts']) for d in decks)}")


if __name__ == "__main__":
    main()
