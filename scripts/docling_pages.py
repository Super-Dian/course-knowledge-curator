#!/usr/bin/env python3
"""Export page-aligned structured data from a Docling JSON document.

Usage:
  python docling_pages.py <docling.json> <out_dir> [--source-name NAME]

Writes <out_dir>/pages.jsonl (one record per page) and <out_dir>/manifest.json.
Docling's PPTX backend names body groups slide-0..slide-N in slide order, so the
body traversal gives reading order; page_no in provenance is the authoritative
page/slide number.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
from pathlib import Path


def load(doc: dict) -> tuple[dict, dict, dict]:
    refs = {}

    def index(collection: str) -> None:
        for item in doc.get(collection, []) or []:
            if "self_ref" in item:
                refs[item["self_ref"]] = item

    for collection in ("texts", "pictures", "tables", "groups"):
        index(collection)
    return refs, doc.get("pages", {}) or {}, doc


def bbox_of(item: dict) -> list[float] | None:
    prov = item.get("prov") or []
    if not prov:
        return None
    b = prov[0].get("bbox")
    if not b:
        return None
    return [round(b[k], 1) for k in ("l", "t", "r", "b")]


def page_of(item: dict, fallback: int) -> int:
    prov = item.get("prov") or []
    if prov and prov[0].get("page_no"):
        return int(prov[0]["page_no"])
    return fallback


def walk(ref: str, refs: dict, page_no: int, out: list, depth: int = 0) -> None:
    item = refs.get(ref)
    if item is None or depth > 60:
        return
    itype = item.get("label") or item.get("name") or ""
    if "text" in item and item.get("text", "").strip():
        prov = item.get("prov") or [{}]
        out.append({
            "kind": itype,
            "text": item.get("text", "").strip(),
            "page": page_of(item, page_no),
            "bbox": bbox_of(item),
        })
    elif itype == "picture":
        out.append({
            "kind": "picture",
            "text": f"[IMAGE {len(out) + 1}]",
            "page": page_of(item, page_no),
            "bbox": bbox_of(item),
            "image_ref": item.get("self_ref"),
        })
    elif itype == "table":
        cells = []
        for row in item.get("data", {}).get("table_cells", []):
            cells.append(row.get("text", ""))
        out.append({
            "kind": "table",
            "text": " | ".join(c for c in cells if c),
            "page": page_of(item, page_no),
            "bbox": bbox_of(item),
        })
    for child in item.get("children", []) or []:
        cref = child.get("$ref") if isinstance(child, dict) else None
        if cref:
            walk(cref, refs, page_of(item, page_no), out, depth + 1)


def clean_title(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("json_path")
    ap.add_argument("out_dir")
    ap.add_argument("--source-name", default=None)
    args = ap.parse_args()

    src = Path(args.json_path)
    doc = json.loads(src.read_text(encoding="utf-8"))
    refs, pages, _ = load(doc)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    page_blocks: dict[int, list] = {int(p["page_no"]): [] for p in pages.values()}
    collected: list = []
    for child in doc.get("body", {}).get("children", []) or []:
        ref = child.get("$ref")
        if ref:
            walk(ref, refs, 1, collected)
    for block in collected:
        page_no = block.get("page") or 1
        page_blocks.setdefault(page_no, []).append(block)

    records = []
    for page_no in sorted(page_blocks):
        blocks = page_blocks[page_no]
        titles = [b for b in blocks if b["kind"] in ("title", "section_header")]
        title = clean_title(titles[0]["text"]) if titles else ""
        if not title:
            for b in blocks:
                if b["kind"] == "paragraph" and len(b["text"]) <= 40:
                    title = clean_title(b["text"])
                    break
        records.append({
            "page_number": page_no,
            "title": title,
            "blocks": blocks,
            "char_count": sum(len(b["text"]) for b in blocks),
            "picture_count": sum(1 for b in blocks if b["kind"] == "picture"),
            "table_count": sum(1 for b in blocks if b["kind"] == "table"),
            "empty": not blocks,
        })

    with (out_dir / "pages.jsonl").open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    pictures_dir = out_dir / "pictures"
    pictures_dir.mkdir(exist_ok=True)
    exported = 0
    for ref, item in refs.items():
        if item.get("label") != "picture":
            continue
        image = item.get("image", {}) or {}
        uri = image.get("uri", "")
        ext = (image.get("mimetype") or "image/png").split("/")[-1]
        ext = "jpg" if ext in ("jpeg", "jpg") else ext
        page = page_of(item, 0)
        pic_name = f"p{page:03d}_{exported:03d}.{ext}"
        if uri.startswith("data:"):
            m = re.match(r"data:image/(\w+);base64,(.*)", uri, re.S)
            if not m:
                continue
            ext = "jpg" if m.group(1) in ("jpeg", "jpg") else m.group(1)
            (pictures_dir / f"p{page:03d}_{exported:03d}.{ext}").write_bytes(base64.b64decode(m.group(2)))
            exported += 1
            continue
        if not uri:
            continue
        candidates = [Path(uri), src.parent / uri, src.parent / Path(uri).name]
        found = next((p for p in candidates if p.is_file()), None)
        if found is None:
            hits = list(src.parent.rglob(Path(uri).name))
            found = hits[0] if hits else None
        if found is not None:
            (pictures_dir / pic_name).write_bytes(found.read_bytes())
            exported += 1

    manifest = {
        "source_file": args.source_name or doc.get("name") or src.stem,
        "docling_schema": doc.get("schema_name"),
        "page_count": len(records),
        "pages_with_text": sum(1 for r in records if r["char_count"] > 0),
        "empty_pages": [r["page_number"] for r in records if r["empty"]],
        "pictures_exported": exported,
        "pictures_total": len(doc.get("pictures", [])),
        "tables_total": len(doc.get("tables", [])),
        "chars_total": sum(r["char_count"] for r in records),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
