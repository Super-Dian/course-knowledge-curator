#!/usr/bin/env python3
"""INGEST: parse a batch of PPTX/PDF files with Docling and build page records.

Usage:
  python batch_parse.py --input <dir-or-files...> --out work/batch1 \
      [--slug-map map.json] [--ocr] [--course NAME]

Layout per file:
  <out>/parsed/<slug>/<stem>.{md,json}
  <out>/pages/<slug>/pages.jsonl            (page-aligned records)
  <out>/pages/<slug>/pages_enriched.jsonl   (+ OMML formulas for PPTX)
  <out>/pages/<slug>/manifest.json
  <out>/extract_input/<slug>.md
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from ckw_utils import atomic_write_text, resolve_executable

HERE = Path(__file__).resolve().parent
PYTHON = str(Path(sys.executable))
DOCLING = resolve_executable("docling") or str(Path(sys.executable).parent / "docling")


def slugify(text: str, fallback: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    if len(text) < 2 or text.isdigit():
        return fallback
    return text[:40]


def pptx_slides(path: Path) -> int:
    with zipfile.ZipFile(path) as z:
        return len([n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)])


def pdf_pages(path: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(path)).pages)


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def parse_one(path: Path, out_root: Path, slug: str, ocr: bool, course: str) -> dict:
    t0 = time.time()
    if not Path(DOCLING).exists():
        raise RuntimeError("docling executable not found; install via references/docling-workflow.md")
    if not path.exists():
        raise FileNotFoundError(f"input file not found: {path}")
    parsed = out_root / "parsed" / slug
    pages_dir = out_root / "pages" / slug
    extract_dir = out_root / "extract_input"
    parsed.mkdir(parents=True, exist_ok=True)
    pages_dir.mkdir(parents=True, exist_ok=True)
    extract_dir.mkdir(parents=True, exist_ok=True)
    cmd = [DOCLING, "convert", str(path), "--to", "md", "--to", "json",
           "--image-export-mode", "referenced", "--output", str(parsed)]
    if path.suffix.lower() == ".pdf" and ocr:
        cmd += ["--ocr", "--ocr-mode", "full_page", "--ocr-engine", "rapidocr"]
    run(cmd)
    jsons = list(parsed.glob("*.json"))
    if not jsons:
        raise RuntimeError(f"no Docling JSON for {path}")
    doc_json = jsons[0]
    run([PYTHON, str(HERE / "docling_pages.py"), str(doc_json), str(pages_dir),
         "--source-name", path.name])
    pages = pages_dir / "pages.jsonl"
    enriched = pages_dir / "pages.jsonl"
    if path.suffix.lower() == ".pptx":
        run([PYTHON, str(HERE / "omml_latex.py"), str(path), str(pages),
             str(pages_dir / "pages_enriched.jsonl"), "--report", str(pages_dir / "omml_report.json")])
        enriched = pages_dir / "pages_enriched.jsonl"
    else:
        (pages_dir / "pages_enriched.jsonl").write_text(pages.read_text(encoding="utf-8"), encoding="utf-8")
        enriched = pages_dir / "pages_enriched.jsonl"
    run([PYTHON, str(HERE / "build_extract_input.py"), str(enriched), str(extract_dir / f"{slug}.md"),
         "--source-file", path.name, "--course", course])
    records = [json.loads(l) for l in enriched.read_text(encoding="utf-8").splitlines() if l.strip()]
    page_manifest = json.loads((pages_dir / "manifest.json").read_text(encoding="utf-8"))
    expected = pptx_slides(path) if path.suffix.lower() == ".pptx" else (pdf_pages(path) if path.suffix.lower() == ".pdf" else len(records))
    manifest = {
        "source_file": path.name, "source_type": path.suffix.lower().lstrip("."),
        "page_count": expected, "parsed_page_count": len(records),
        "coverage": round(100 * len(records) / max(1, expected), 2),
        "empty_pages": [r["page_number"] for r in records if r.get("empty")],
        "formulas": sum(len(r.get("formulas", [])) for r in records),
        "pictures": sum(r.get("picture_count", 0) for r in records),
        "pictures_exported": page_manifest.get("pictures_exported"),
        "tables": sum(r.get("table_count", 0) for r in records),
        "elapsed_seconds": round(time.time() - t0, 2),
        "status": "ok" if len(records) == expected else "page_count_mismatch",
    }
    atomic_write_text(pages_dir / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--slug-map", help="JSON {filename: slug}")
    ap.add_argument("--ocr", action="store_true")
    ap.add_argument("--course", default="")
    args = ap.parse_args()
    out_root = Path(args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    slug_map = json.loads(Path(args.slug_map).read_text(encoding="utf-8")) if args.slug_map else {}

    files: list[Path] = []
    for item in args.input:
        p = Path(item)
        if p.is_dir():
            files += sorted([x for x in p.iterdir() if x.suffix.lower() in (".pptx", ".pdf", ".docx")])
        else:
            files.append(p)
    results = []
    for i, path in enumerate(files, 1):
        slug = slug_map.get(path.name) or slugify(path.stem, f"deck{i:02d}")
        print(f"[{i}/{len(files)}] {path.name} -> {slug}")
        try:
            results.append(parse_one(path, out_root, slug, args.ocr, args.course))
        except Exception as exc:  # keep going; record failures honestly
            results.append({"source_file": path.name, "status": "failed", "error": str(exc)})
            print(f"  FAILED: {exc}")
    atomic_write_text(out_root / "batch-manifest.json", json.dumps(results, ensure_ascii=False, indent=2))
    ok = sum(1 for r in results if r.get("status") == "ok")
    print(f"done: {ok}/{len(results)} ok")
    for r in results:
        print(f"  {r['source_file']}: {r['status']} {r.get('parsed_page_count','?')}/{r.get('page_count','?')}")
    if ok != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
