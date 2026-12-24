#!/usr/bin/env python3
"""Link example entries in synthesis.json to concepts.

Priority:
  1. manual map  ({example title: concept name})
  2. page membership in deck-level concepts from extraction JSON
  3. page membership in concept sources (fallback for decks without concepts)
  4. conservative title similarity

Usage:
  python link_examples.py courses/<id>/work/synthesis.json \
      --extractions courses/<id>/work/extracted \
      [--manual courses/<id>/work/example_links_manual.json] \
      [--write] [--strict] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

THRESHOLD = 0.45


def norm(s: str) -> str:
    s = (s or "").strip().lower()
    return re.sub(r"[\s\-—_（）()\[\]【】·.,，。:：;；、\"'“”‘’]+", "", s)


def title_score(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    r = SequenceMatcher(None, a, b).ratio()
    if (a in b or b in a) and min(len(a), len(b)) >= 0.4 * max(len(a), len(b)):
        r = max(r, 0.85)
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("synthesis")
    ap.add_argument("--extractions")
    ap.add_argument("--manual")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    syn = json.loads(Path(args.synthesis).read_text(encoding="utf-8"))
    concepts = syn.get("concepts", [])
    examples = syn.get("examples", [])
    ids = {c["id"] for c in concepts}

    resolve = {}
    for c in concepts:
        resolve.setdefault(norm(c["name"]), c["id"])
        for a in c.get("aliases", []):
            resolve.setdefault(norm(a), c["id"])

    # page index: file -> [(concept id, pages)]
    deck_index: dict[str, list[tuple[str, set[int]]]] = defaultdict(list)
    if args.extractions:
        for f in sorted(Path(args.extractions).glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            src = d.get("source_file")
            if not src:
                continue
            for c in d.get("concepts", []):
                cid = resolve.get(norm(c.get("name", "")))
                if not cid:
                    continue
                pages = {s.get("page") for s in c.get("sources", []) if s.get("page")}
                if pages:
                    deck_index[src].append((cid, pages))
    concept_index: dict[str, list[tuple[str, set[int]]]] = defaultdict(list)
    for c in concepts:
        pages = {s.get("page") for s in c.get("sources", []) if s.get("page")}
        for s in c.get("sources", []):
            concept_index[s.get("file")].append((c["id"], pages))

    manual = {}
    if args.manual and Path(args.manual).exists():
        manual = json.loads(Path(args.manual).read_text(encoding="utf-8"))
    manual_norm = {norm(k): resolve.get(norm(v)) for k, v in manual.items()}

    stats = Counter()
    unlinked = []
    for e in examples:
        title = e.get("title", "")
        old = e.get("related_concept_ids", [])
        if old and all(x in ids for x in old):
            stats["already"] += 1
            continue
        e["related_concept_ids"] = []
        cid = manual_norm.get(norm(title))
        if cid:
            e["related_concept_ids"] = [cid]
            stats["manual"] += 1
            continue
        votes: Counter = Counter()
        for s in e.get("sources", []):
            for cid2, pages in deck_index.get(s.get("file"), []):
                if s.get("page") in pages:
                    votes[cid2] += 2
            for cid2, pages in concept_index.get(s.get("file"), []):
                if s.get("page") in pages:
                    votes[cid2] += 1
        if votes:
            top = votes.most_common()
            best_score = top[0][1]
            tied = [cid2 for cid2, v in top if v == best_score]
            if len(tied) > 1:
                name_of = {c["id"]: c["name"] for c in concepts}
                tied.sort(key=lambda x: -title_score(title, name_of.get(x, "")))
            e["related_concept_ids"] = [tied[0]]
            stats["page"] += 1
            continue
        scored = [(title_score(title, c["name"]), c["id"]) for c in concepts]
        for c in concepts:
            for a in c.get("aliases", []):
                scored.append((title_score(title, a), c["id"]))
        scored.sort(reverse=True)
        if scored and scored[0][0] >= THRESHOLD:
            e["related_concept_ids"] = [scored[0][1]]
            stats["title"] += 1
        else:
            unlinked.append(title)

    if args.write:
        Path(args.synthesis).write_text(json.dumps(syn, ensure_ascii=False, indent=1), encoding="utf-8")

    out = {"ok": not (args.strict and unlinked), "examples": len(examples),
           "linked": len(examples) - len(unlinked), "unlinked": len(unlinked),
           "by": dict(stats), "unlinked_titles": unlinked, "written": bool(args.write)}
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(f"examples={out['examples']} linked={out['linked']} unlinked={out['unlinked']} by={out['by']}")
        for t in unlinked:
            print("  UNLINKED:", t)
    if args.strict and unlinked:
        sys.exit(1)


if __name__ == "__main__":
    main()
