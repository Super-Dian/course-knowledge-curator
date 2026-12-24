#!/usr/bin/env python3
"""Validate a course-knowledge extraction against the schema and local rules."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import jsonschema

SCHEMA = Path(__file__).resolve().parent.parent / "references" / "extraction-schema.json"
EXPLICIT_CUES = ("考点", "考试重点", "必考", "重点掌握", "考试要求", "本章重点", "本节重点")


def validate(path: Path, source_name: str | None = None) -> list[str]:
    errors: list[str] = []
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    data = json.loads(path.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(data, schema)
    except jsonschema.ValidationError as exc:
        return [f"schema: {exc.message} at {list(exc.absolute_path)}"]

    if source_name and data["source_file"] != source_name:
        errors.append(f"source_file mismatch: {data['source_file']} != {source_name}")

    pages = data["pages"]
    numbers = [p["page_number"] for p in pages]
    if sorted(numbers) != list(range(1, data["page_count"] + 1)):
        missing = sorted(set(range(1, data["page_count"] + 1)) - set(numbers))
        dup = sorted({n for n in numbers if numbers.count(n) > 1})
        errors.append(f"page coverage: missing={missing[:20]} duplicates={dup[:20]}")
    if data["parsed_page_count"] != data["page_count"]:
        errors.append(f"parsed_page_count {data['parsed_page_count']} != page_count {data['page_count']}")

    ids: set[str] = set()
    for p in pages:
        if p["processing_status"] != "processed":
            errors.append(f"p{p['page_number']}: processing_status must be processed")
        for item in p["knowledge_items"]:
            if item["id"] in ids:
                errors.append(f"duplicate knowledge id {item['id']}")
            ids.add(item["id"])
            if item["exam"]["explicit"]:
                ev = item["exam"].get("evidence", "")
                if not any(cue in ev for cue in EXPLICIT_CUES):
                    errors.append(
                        f"{item['id']}: exam.explicit=true but evidence lacks an explicit cue: {ev!r}"
                    )
            if not item["exam"]["explicit"] and item["exam"]["inferred"]:
                if not item["exam"].get("evidence"):
                    errors.append(f"{item['id']}: inferred exam without evidence")
            if item["needs_review"] and not item.get("review_reason"):
                errors.append(f"{item['id']}: needs_review without review_reason")
            if item["source"]["file"] != data["source_file"]:
                errors.append(f"{item['id']}: source.file mismatch")
            if item["source"]["page"] != p["page_number"]:
                errors.append(f"{item['id']}: source.page {item['source']['page']} != page {p['page_number']}")
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("json_file")
    ap.add_argument("--source-name")
    args = ap.parse_args()
    errs = validate(Path(args.json_file), args.source_name)
    if errs:
        print(f"FAIL {args.json_file}")
        for e in errs[:40]:
            print(" -", e)
        sys.exit(1)
    data = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    items = sum(len(p["knowledge_items"]) for p in data["pages"])
    review = sum(1 for p in data["pages"] for i in p["knowledge_items"] if i["needs_review"])
    print(f"PASS {args.json_file}: pages={len(data['pages'])} items={items} review={review}")


if __name__ == "__main__":
    main()
