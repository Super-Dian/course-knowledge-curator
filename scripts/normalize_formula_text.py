#!/usr/bin/env python3
"""Normalize LaTeX in extraction JSON after OMML converter fixes.

- inserts a space after letter-ending commands when glued to a symbol/letter
- maps \\~ to \\sim, repairs \\left{ / \\right} escaping
- when a page's corrected formula normalizes to the same token stream, replaces
  the old string with the corrected one
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

CMD_SPACE = re.compile(r"(\\(?:[A-Za-z]+))(?=[A-Za-z])")


def norm(latex: str) -> str:
    s = latex.replace("\\left{", "\\left\\{").replace("\\right}", "\\right\\}")
    s = s.replace("\\~", "\\sim")
    s = CMD_SPACE.sub(r"\1 ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def key(latex: str) -> str:
    return re.sub(r"[\s{}]", "", norm(latex))


def fix_formulas(items: list[dict], page_formulas: list) -> tuple[int, int]:
    corrected = []
    for f in page_formulas:
        latex = f if isinstance(f, str) else f.get("latex", "")
        corrected.append((key(latex), norm(latex)))
    changes = 0
    replaced = 0
    for item in items:
        for f in item.get("formulas", []) or []:
            if not isinstance(f, dict) or not f.get("latex"):
                continue
            old = f["latex"]
            new = norm(old)
            for k, c in corrected:
                if k and k == key(old):
                    new = c
                    replaced += 1
                    break
            if new != old:
                f["latex"] = new
                changes += 1
    return changes, replaced


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("extraction")
    ap.add_argument("pages_enriched")
    args = ap.parse_args()
    ext_path = Path(args.extraction)
    data = json.loads(ext_path.read_text(encoding="utf-8"))
    pages = {json.loads(l)["page_number"]: json.loads(l)
             for l in Path(args.pages_enriched).read_text(encoding="utf-8").splitlines() if l.strip()}
    total_changes = total_replaced = 0
    for page in data["pages"]:
        src = pages.get(page["page_number"], {})
        c, r = fix_formulas(page.get("knowledge_items", []), src.get("formulas", []))
        total_changes += c
        total_replaced += r
        for f in page.get("formulas", []) or []:
            if isinstance(f, dict) and f.get("latex"):
                f["latex"] = norm(f["latex"])
                total_changes += 1
    ext_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{ext_path.name}: changed={total_changes} replaced_from_page={total_replaced}")


if __name__ == "__main__":
    main()
