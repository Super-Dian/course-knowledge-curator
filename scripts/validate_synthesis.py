#!/usr/bin/env python3
"""Validate synthesis.json and its coverage ledger against extraction files."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

EXPLICIT_CUES = ("考点", "考试重点", "必考", "重点掌握", "考试要求", "本章重点", "本节重点")
EXAMPLE_KP_RE = re.compile(r"^\s*(?:例|习题|例题|示例|反例|正例|举例)")
EXAMPLE_ROLE_RE = re.compile(r"(?:^example_solution$|^\s*(?:例\s*\d*|例[：:]|例题|习题\s*\d*|示例)|示例|例题中|中.*?例题|中.*?习题)", re.I)


def review_target_valid(c: dict, target: str | None) -> bool:
    if not target:
        return False
    if target in ("definition", "derivation"):
        return bool(c.get(target))
    ks = c.get("knowledge_supplement") or {}
    if target == "knowledge_supplement.summary":
        return bool(ks.get("summary"))
    m = re.match(r"^knowledge_supplement\.(notes|formulas)\[(\d+)\]$", target)
    if m:
        items = ks.get(m.group(1)) or []
        return 0 <= int(m.group(2)) < len(items)
    m = re.match(r"^(key_points|formulas|conditions|properties|sources|examples)\[(\d+)\]$", target)
    if m:
        items = c.get(m.group(1)) or []
        return 0 <= int(m.group(2)) < len(items)
    return False


def concrete_formula(f: dict) -> str | None:
    plain = (f.get("plain") or "").strip()
    latex = (f.get("latex") or "").strip()
    txt = plain + " || " + latex
    if re.search(r"\d{1,3}(?:,\d{3})+", txt):
        return "comma-num"
    if re.search(r"(?:=|≈|\\approx)\s*\d+\.\d+", plain) or re.search(r"(?:=|\\approx)\s*\d+\.\d+", latex):
        return "decimal-result"
    if re.search(r"=\s*\d{2,}\s*(?:万|元|次|bit|%)?(?:\s|$|；|;)", plain):
        return "int-result"
    if re.search(r"=\s*\d{2,}\s*(?:万|元|次|bit|%)?(?:\s*$)", latex):
        return "int-result-latex"
    if re.search(r"\d{3,}\s*(?:万|元|次|bit)", plain):
        return "quantity"
    if re.search(r"(?:=|≈)\s*\d+\s*%", plain) or re.search(r"=\s*\d+\\%", latex):
        return "percent-result"
    if re.search(r"=\s*(?:PV|FV|PMT|NPV|IRR|NPER)\s*[（(][^)）]*\d", plain) and not re.search(r"rate|nper|pmt\s*=", plain, re.I):
        return "excel-call"
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("synthesis")
    ap.add_argument("--extractions", required=True)
    ap.add_argument("--strict-links", action="store_true",
                    help="fail when an example has no related_concept_ids")
    args = ap.parse_args()
    syn = json.loads(Path(args.synthesis).read_text(encoding="utf-8"))
    errors: list[str] = []
    ids = {c["id"] for c in syn.get("concepts", [])}
    if len(ids) != len(syn.get("concepts", [])):
        errors.append("duplicate concept ids")
    for ch in syn.get("chapters", []):
        for cid in ch.get("concept_ids", []):
            if cid not in ids:
                errors.append(f"chapter {ch.get('name')}: unknown concept {cid}")
    for rel in syn.get("relations", []):
        if rel.get("from") not in ids or rel.get("to") not in ids:
            errors.append(f"relation endpoints unknown: {rel.get('from')} -> {rel.get('to')}")
        if rel.get("type") not in ("part_of", "prerequisite_of", "derived_from", "related_to", "contradicts", "applied_in"):
            errors.append(f"bad relation type {rel.get('type')}")
        if rel.get("type") != "related_to" and not rel.get("evidence"):
            errors.append(f"relation {rel.get('from')}->{rel.get('to')} lacks evidence")
    warnings: list[str] = []
    unlinked: list[str] = []
    for ex in syn.get("examples", []) or []:
        title = ex.get("title") or ex.get("id") or "?"
        rel = ex.get("related_concept_ids") or []
        if not rel:
            unlinked.append(title)
        for x in rel:
            if x not in ids:
                errors.append(f"example {title}: unknown concept {x}")
    if unlinked:
        warnings.append(f"examples without linked concept: {len(unlinked)} (first: {unlinked[:5]})")
        if args.strict_links:
            errors.append(f"examples without related_concept_ids: {len(unlinked)} (first: {unlinked[:10]})")

    for c in syn.get("concepts", []):
        if not c.get("sources"):
            errors.append(f"{c['id']} has no sources")
        for kp in c.get("key_points", []) or []:
            if EXAMPLE_KP_RE.match(kp or ""):
                errors.append(f"{c['id']}: key_points contains example material (move to examples): {kp[:50]}")
        for f in c.get("formulas", []) or []:
            role = f.get("role", "") or ""
            why = "role" if (role.lower() == "example_solution" or EXAMPLE_ROLE_RE.search(role)) else concrete_formula(f)
            if why:
                warnings.append(
                    f"{c['id']}: formula looks example-specific ({why}): "
                    f"{(f.get('plain') or f.get('latex') or '')[:60]}")
        exam = c.get("exam") or {}
        if exam.get("status") == "explicit":
            ev = " ".join(exam.get("evidence", []))
            if not any(cue in ev for cue in EXPLICIT_CUES):
                errors.append(f"{c['id']}: explicit exam without explicit cue")
        if c.get("needs_review") and not c.get("review_reasons") and not c.get("review_blocks"):
            errors.append(f"{c['id']}: needs_review without review_reasons")
        rbs = c.get("review_blocks") or []
        if c.get("needs_review") and c.get("review_reasons") and not rbs:
            warnings.append(f"{c['id']}: needs_review has no block-level review_blocks")
        seen_rb_ids: set[str] = set()
        source_pages = {int(s.get("page", 0)) for s in c.get("sources", []) if s.get("page")}
        for rb in rbs:
            rid = rb.get("id")
            if not rid:
                errors.append(f"{c['id']}: review_blocks item missing id")
            elif rid in seen_rb_ids:
                errors.append(f"{c['id']}: duplicate review_blocks id {rid}")
            seen_rb_ids.add(rid or "")
            if not (rb.get("reason") or "").strip():
                errors.append(f"{c['id']}: review_blocks {rid} missing reason")
            target = rb.get("target")
            if target and not review_target_valid(c, target):
                errors.append(f"{c['id']}: review_blocks {rid} invalid target {target}")
            if not target and not rb.get("quote"):
                errors.append(f"{c['id']}: review_blocks {rid} needs target or quote")
            for p in rb.get("pages") or ([rb.get("page")] if rb.get("page") else []):
                try:
                    if int(p) not in source_pages:
                        warnings.append(f"{c['id']}: review_blocks {rid} page {p} not in sources")
                except (TypeError, ValueError):
                    warnings.append(f"{c['id']}: review_blocks {rid} invalid page {p!r}")

    # coverage ledger
    all_items = set()
    for p in Path(args.extractions).glob("*.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        if "pages" not in data:
            continue
        for page in data["pages"]:
            for item in page.get("knowledge_items", []):
                all_items.add(item["id"])
    mapped = set()
    for c in syn.get("concepts", []):
        mapped |= set(c.get("source_item_ids", []))
    for ex in syn.get("examples", []):
        mapped |= set(ex.get("source_item_ids", []))
    unmerged = {x.get("item_id") for x in syn.get("unmerged_items", []) if isinstance(x, dict)}
    pending = {x.get("item_id") for x in syn.get("pending_review", []) if isinstance(x, dict)}
    covered = mapped | unmerged | pending
    missing = sorted(all_items - covered)
    unknown = sorted(covered - all_items)
    if missing:
        errors.append(f"items without destination: {len(missing)} (first: {missing[:10]})")
    if unknown:
        errors.append(f"ledger references unknown items: {len(unknown)} (first: {unknown[:10]})")

    if errors:
        print(f"FAIL {args.synthesis}")
        for e in errors[:40]:
            print(" -", e)
        sys.exit(1)
    print(f"PASS {args.synthesis}: concepts={len(ids)} relations={len(syn.get('relations', []))} "
          f"items={len(all_items)} mapped={len(mapped)} unmerged={len(unmerged)} pending={len(pending)}")
    for w in warnings:
        print("WARN", w)


if __name__ == "__main__":
    main()
